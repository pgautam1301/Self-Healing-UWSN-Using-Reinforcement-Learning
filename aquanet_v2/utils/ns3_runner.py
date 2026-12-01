"""
ns3_runner.py - Isolated NS-3 Execution Runner for AquaNet v2.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet v2 to NS-3 WSL Execution Bridge

Spawns and monitors the validated NS-3 self-healing executable inside WSL,
passing user-configured topologies, RL parameters, and seed settings.
Preserves execution artifacts (logs, configs, command traces) in unique directories.
"""

import os
import re
import json
import time
import subprocess
import threading
from datetime import datetime
from typing import Dict, Any, Tuple, Optional, List, Union

# Import topology exporter from Step 2
try:
    from models.uwsn_graph import NetworkGraph
    from utils.ns3_topology_export import export_graph_to_ns3_json, validate_ns3_topology_json_file
except ImportError:
    from aquanet_v2.models.uwsn_graph import NetworkGraph
    from aquanet_v2.utils.ns3_topology_export import export_graph_to_ns3_json, validate_ns3_topology_json_file


# ---------------------------------------------------------------------------
# Constants & Defaults
# ---------------------------------------------------------------------------
# Compiled NS-3 program inside WSL. Each computer has its own path, so it is read from (first found):
#   1. the environment variable AQUANET_NS3_EXE
#   2. the file aquanet_v2/ns3_path.txt (one line: the full WSL path; not stored in git)
#   3. the path on the original development machine
_FALLBACK_NS3_EXECUTABLE = "/home/gautam/ns3_p10_out/scratch/ns3.41-self-healing-verify-default"
NS3_PATH_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ns3_path.txt")


def _configured_ns3_executable() -> str:
    env = os.environ.get("AQUANET_NS3_EXE", "").strip()
    if env:
        return env
    try:
        with open(NS3_PATH_FILE, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return line
    except OSError:
        pass
    return _FALLBACK_NS3_EXECUTABLE


DEFAULT_NS3_EXECUTABLE = _configured_ns3_executable()

# Path to the canonical results directory (relative to project root)
_UTILS_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_UTILS_DIR)
_PROJECT_ROOT = os.path.dirname(_APP_DIR)
DEFAULT_RUNS_DIR = os.path.join(_PROJECT_ROOT, "results_p10_recovery", "dashboard_runs")

# Simulation parameter constraints
MIN_SIM_DURATION = 5.0
MAX_SIM_DURATION = 6000.0
MIN_SEED = 1
MAX_SEED = 999999
MIN_PACKET_COUNT = 10
MAX_PACKET_COUNT = 1000
DEFAULT_PACKET_COUNT = 100
SUPPORTED_PACKET_INTERVALS = (0.5, 1.0, 2.0, 5.0)
DEFAULT_PACKET_INTERVAL = 1.0
DEFAULT_TIMEOUT_SECONDS = 300.0
DEFAULT_WSL_PREFLIGHT_TIMEOUT_SECONDS = 45.0
MIN_WSL_PREFLIGHT_TIMEOUT_SECONDS = 1.0
MAX_WSL_PREFLIGHT_TIMEOUT_SECONDS = 300.0

# ---------------------------------------------------------------------------
# Status Constants
# ---------------------------------------------------------------------------
STATUS_IDLE = "IDLE"
STATUS_STARTING = "STARTING"
STATUS_RUNNING = "RUNNING"
STATUS_COMPLETED = "COMPLETED"
STATUS_FAILED = "FAILED"
STATUS_CANCELLED = "CANCELLED"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_VALIDATION_ERROR = "VALIDATION_ERROR"
STATUS_EXECUTION_ERROR = "EXECUTION_ERROR"

# Concurrency management: single simulation at a time
_sim_lock = threading.Lock()
_context_lock = threading.Lock()
_active_process: Optional[subprocess.Popen] = None


class SimulationRunContext:
    """
    Thread-safe context tracking the state and execution artifacts
    of an active or completed NS-3 simulation run.
    """

    def __init__(
        self,
        run_id: str,
        output_dir: str,
        log_path: str,
        config_path: str,
        command_path: str,
        topology_path: str,
        command: List[str]
    ):
        self.run_id = run_id
        self.output_dir = output_dir
        self.log_path = log_path
        self.config_path = config_path
        self.command_path = command_path
        self.topology_path = topology_path
        self.command = command
        self.status = STATUS_STARTING
        self.pid: Optional[int] = None
        self.start_time = time.time()
        self.end_time: Optional[float] = None
        self.lines_written: int = 0
        self.exit_code: Optional[int] = None
        self.error_message: str = ""
        self.process: Optional[subprocess.Popen] = None
        self.thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    @property
    def is_alive(self) -> bool:
        with self._lock:
            if self.status in (STATUS_STARTING, STATUS_RUNNING):
                if self.process is not None:
                    return self.process.poll() is None
                return True
            return False

    @property
    def elapsed_seconds(self) -> float:
        if self.end_time is not None:
            return round(self.end_time - self.start_time, 2)
        return round(time.time() - self.start_time, 2)

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "run_id": self.run_id,
                "status": self.status,
                "pid": self.pid,
                "log_path": self.log_path,
                "output_dir": self.output_dir,
                "config_path": self.config_path,
                "command_path": self.command_path,
                "topology_path": self.topology_path,
                "command": self.command,
                "start_time": self.start_time,
                "elapsed_seconds": self.elapsed_seconds,
                "lines_written": self.lines_written,
                "is_alive": self.is_alive,
                "exit_code": self.exit_code,
                "error_message": self.error_message
            }


_active_context: Optional[SimulationRunContext] = None


# ---------------------------------------------------------------------------
# Path & Environment Helpers
# ---------------------------------------------------------------------------
def win_to_wsl_path(win_path: str) -> str:
    """
    Converts a Windows path to its WSL mount path.
    e.g. C:\\Users\\Gautam\\file.json -> /mnt/c/Users/Gautam/file.json
    Handles forward and backward slashes cleanly.
    """
    if not win_path:
        return ""
    p = win_path.replace("\\", "/").strip()
    m = re.match(r"^([A-Za-z]):/(.*)$", p)
    if m:
        drive = m.group(1).lower()
        rest = m.group(2)
        return f"/mnt/{drive}/{rest}"
    return p


def is_simulation_running() -> bool:
    """Returns True if an NS-3 simulation process is currently running."""
    global _active_process, _active_context
    if _active_process is not None and _active_process.poll() is None:
        return True
    if _active_context is not None and _active_context.is_alive:
        return True
    return False


def get_active_run_context() -> Optional[SimulationRunContext]:
    """Returns the current active simulation run context, if any."""
    global _active_context
    with _context_lock:
        return _active_context


def get_simulation_status(run_id: Optional[str] = None) -> Dict[str, Any]:
    """Returns the current status dictionary of the simulation."""
    global _active_context
    with _context_lock:
        if _active_context is None:
            return {
                "status": STATUS_IDLE,
                "is_alive": False,
                "elapsed_seconds": 0.0,
                "lines_written": 0
            }
        if run_id and _active_context.run_id != run_id:
            return {
                "status": STATUS_IDLE,
                "is_alive": False,
                "elapsed_seconds": 0.0,
                "lines_written": 0
            }
        return _active_context.to_dict()


def cancel_simulation(run_id: Optional[str] = None, timeout_kill: float = 2.0) -> bool:
    """
    Cancels the currently running NS-3 simulation process.
    Terminates subprocess cleanly and kills WSL background process if needed.
    """
    global _active_context, _active_process
    with _context_lock:
        ctx = _active_context
        if ctx is not None and ctx.is_alive:
            if run_id and ctx.run_id != run_id:
                return False
            ctx._stop_event.set()
            if ctx.process and ctx.process.poll() is None:
                try:
                    ctx.process.terminate()
                    try:
                        ctx.process.wait(timeout=timeout_kill)
                    except (subprocess.TimeoutExpired, Exception):
                        ctx.process.kill()
                except Exception:
                    pass
            try:
                subprocess.run(["wsl", "pkill", "-9", "-f", "ns3.41-self-healing-verify"], timeout=2, capture_output=True)
            except Exception:
                pass
            with ctx._lock:
                ctx.status = STATUS_CANCELLED
                if ctx.end_time is None:
                    ctx.end_time = time.time()
            return True

        if _active_process is not None and _active_process.poll() is None:
            try:
                _active_process.terminate()
                try:
                    _active_process.wait(timeout=timeout_kill)
                except (subprocess.TimeoutExpired, Exception):
                    _active_process.kill()
            except Exception:
                pass
            try:
                subprocess.run(["wsl", "pkill", "-9", "-f", "ns3.41-self-healing-verify"], timeout=2, capture_output=True)
            except Exception:
                pass
            return True

        return False


def get_unique_run_dir(
    base_dir: str = DEFAULT_RUNS_DIR,
    run_label: str = "aquanet_v2"
) -> str:
    """
    Generates a unique, timestamped output directory.
    Format: run_YYYYMMDD_HHMMSS_<safe_label>
    Ensures that existing directories are never overwritten.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_label = re.sub(r"[^a-zA-Z0-9_\-]", "_", run_label.strip())[:35]
    if not safe_label:
        safe_label = "aquanet_v2"
    
    dirname = f"run_{timestamp}_{safe_label}"
    out_dir = os.path.join(base_dir, dirname)
    
    # Handle potential collisions within the same second
    counter = 1
    orig_dir = out_dir
    while os.path.exists(out_dir):
        out_dir = f"{orig_dir}_{counter}"
        counter += 1
        
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


# ---------------------------------------------------------------------------
# Preflight Validation
# ---------------------------------------------------------------------------
def _resolve_wsl_preflight_timeout(timeout_seconds: Optional[float] = None) -> float:
    """
    Resolves the configurable timeout (seconds) used for WSL preflight checks.
    Priority: explicit argument > AQUANET_WSL_PREFLIGHT_TIMEOUT env var > 45.0s default.
    """
    if timeout_seconds is not None:
        return max(0.1, float(timeout_seconds))
    env_val = os.environ.get("AQUANET_WSL_PREFLIGHT_TIMEOUT", "").strip()
    if env_val:
        try:
            return max(0.1, float(env_val))
        except ValueError:
            pass
    return DEFAULT_WSL_PREFLIGHT_TIMEOUT_SECONDS


def _decode_wsl_output(raw: Any) -> str:
    """Decodes WSL stdout/stderr cleanly, handling UTF-16LE output on Windows."""
    if not raw:
        return ""
    if isinstance(raw, bytes):
        if b"\x00" in raw:
            try:
                return raw.decode("utf-16-le", errors="replace").replace("\x00", "").strip()
            except Exception:
                pass
        return raw.decode("utf-8", errors="replace").replace("\x00", "").strip()
    return str(raw).replace("\x00", "").strip()


def check_wsl_availability(timeout_seconds: Optional[float] = None) -> Tuple[bool, str]:
    """
    Checks whether WSL is available and responsive on the Windows host.
    Uses a configurable timeout (default 45s) to tolerate cold WSL startup.
    """
    eff_timeout = _resolve_wsl_preflight_timeout(timeout_seconds)
    try:
        proc = subprocess.run(
            ["wsl", "--status"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=eff_timeout
        )
        out_text = _decode_wsl_output(proc.stdout)
        err_text = _decode_wsl_output(proc.stderr)
        if proc.returncode == 0:
            return True, "WSL is available and active."
        detail = err_text or out_text or f"exit code {proc.returncode}"
        return False, f"WSL returned non-zero status code ({proc.returncode}): {detail}"
    except FileNotFoundError:
        return False, "WSL binary ('wsl.exe') not found in system PATH."
    except subprocess.TimeoutExpired:
        return False, f"WSL status check timed out after {eff_timeout:.1f} seconds."
    except Exception as e:
        return False, f"Error probing WSL: {str(e)}"


def check_ns3_binary_in_wsl(
    executable_path: str = DEFAULT_NS3_EXECUTABLE,
    timeout_seconds: Optional[float] = None,
    warm_retries: int = 1
) -> Tuple[bool, str]:
    """
    Checks if the specified NS-3 executable exists and has execute permissions inside WSL.
    Uses a configurable preflight timeout (default 45s) and distinguishes cold-startup
    timeouts / WSL launch errors from a genuinely missing executable.
    """
    if not executable_path or not str(executable_path).strip():
        return False, "NS-3 executable path is empty."

    eff_timeout = _resolve_wsl_preflight_timeout(timeout_seconds)
    cmd = ["wsl", "test", "-x", executable_path]
    attempts = max(1, 1 + int(warm_retries))

    for attempt in range(attempts):
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=eff_timeout
            )
            out_text = _decode_wsl_output(proc.stdout)
            err_text = _decode_wsl_output(proc.stderr)

            if proc.returncode == 0:
                return True, f"Executable verified inside WSL: '{executable_path}'."

            # Genuine WSL launch/distro error emits diagnostics or non-'test -x' exit codes
            if proc.returncode != 1 or err_text or out_text:
                detail = err_text or out_text or f"WSL exited with code {proc.returncode}"
                return False, f"WSL error while checking executable '{executable_path}': {detail}"

            return False, (f"NS-3 executable not found or not executable inside WSL: '{executable_path}'. "
                           "Put the full WSL path of your build in aquanet_v2/ns3_path.txt "
                           "(or set AQUANET_NS3_EXE) and restart the app.")
        except FileNotFoundError:
            return False, "WSL binary ('wsl.exe') not found in system PATH."
        except subprocess.TimeoutExpired:
            if attempt < attempts - 1:
                continue
            return (
                False,
                f"WSL preflight check timed out after {eff_timeout:.1f}s while checking "
                f"'{executable_path}' (WSL cold startup did not finish in time; executable existence unverified)."
            )
        except Exception as e:
            return False, f"Failed to test NS-3 binary in WSL: {str(e)}"

    return False, f"WSL preflight check did not complete for '{executable_path}'."


def compute_sufficient_sim_duration(
    packet_count: Optional[int],
    packet_interval: Optional[float],
    requested_duration: float = 60.0
) -> float:
    """
    Computes the minimum simulation duration required for initial warmup (3.0s),
    all packet transmissions (packet_count * packet_interval), and post-TX
    acoustic propagation, ACKs, and self-healing recovery (+15.0s).
    Returns max(requested_duration, required_duration).
    """
    dur = float(requested_duration or 60.0)
    if packet_count is not None and int(packet_count) > 0:
        eff_interval = float(packet_interval) if (packet_interval is not None and float(packet_interval) > 0.0) else 2.0
        min_needed = 3.0 + (int(packet_count) * eff_interval) + 15.0
        if dur < min_needed:
            dur = round(min_needed, 2)
    return dur


def validate_runner_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Validates all simulation parameters before spawning the process.
    Returns (is_valid, list_of_issues).
    """
    issues = []

    # 1. Duration check
    sim_dur = config.get("sim_duration", 60.0)
    if not isinstance(sim_dur, (int, float)) or sim_dur < MIN_SIM_DURATION or sim_dur > MAX_SIM_DURATION:
        issues.append(f"Simulation duration must be between {MIN_SIM_DURATION}s and {MAX_SIM_DURATION}s (received {sim_dur}).")

    # 2. Seed check
    seed = config.get("seed", 10)
    if not isinstance(seed, int) or seed < MIN_SEED or seed > MAX_SEED:
        issues.append(f"Random seed must be an integer between {MIN_SEED} and {MAX_SEED} (received {seed}).")

    # 3. RL Weight check
    rl_weight = config.get("rl_weight", 0.4)
    if not isinstance(rl_weight, (int, float)) or rl_weight < 0.0 or rl_weight > 1.0:
        issues.append(f"RL weight must be a float between 0.0 and 1.0 (received {rl_weight}).")

    # 4. Traffic Load
    traffic_load = config.get("traffic_load", "normal")
    if traffic_load not in ("normal", "high"):
        issues.append(f"Traffic load must be 'normal' or 'high' (received '{traffic_load}').")

    # 4b. Packet Count & Packet Interval checks (when supplied)
    if "packet_count" in config and config["packet_count"] is not None:
        pkt_cnt = config["packet_count"]
        if isinstance(pkt_cnt, bool) or not isinstance(pkt_cnt, int) or pkt_cnt < MIN_PACKET_COUNT or pkt_cnt > MAX_PACKET_COUNT:
            issues.append(
                f"Packet count must be an integer between {MIN_PACKET_COUNT} and {MAX_PACKET_COUNT} (received {pkt_cnt})."
            )

    if "packet_interval" in config and config["packet_interval"] is not None:
        pkt_int = config["packet_interval"]
        if isinstance(pkt_int, bool) or not isinstance(pkt_int, (int, float)) or float(pkt_int) <= 0.0:
            issues.append(f"Packet interval must be a positive number (received {pkt_int}).")
        elif float(pkt_int) not in SUPPORTED_PACKET_INTERVALS:
            issues.append(
                f"Packet interval must be one of {SUPPORTED_PACKET_INTERVALS} seconds (received {pkt_int})."
            )

    # 4c. Initial Route Mode check (when supplied)
    if "initial_route_mode" in config and config["initial_route_mode"] is not None:
        rmode = str(config["initial_route_mode"]).lower()
        if rmode not in ("auto", "manual"):
            issues.append(f"Initial route mode must be 'auto' or 'manual' (received '{rmode}').")
        elif rmode == "manual":
            req_route = config.get("requested_initial_route")
            if not isinstance(req_route, (list, tuple)) or len(req_route) < 2:
                issues.append("Manual initial route mode requires a valid route path with at least 2 nodes.")

    # 5. Boolean flags
    for bool_key in ("use_16_states", "continuous_learning", "self_healing"):
        val = config.get(bool_key, True)
        if not isinstance(val, bool):
            issues.append(f"Parameter '{bool_key}' must be boolean (received {type(val)}).")

    # 6. Optional Q-table paths
    load_qtable = config.get("load_qtable_path", "")
    if load_qtable and os.path.isfile(load_qtable):
        cmd_ok = True  # path verified
    else:
        cmd_ok = False
    if load_qtable and not cmd_ok:
        issues.append(f"Q-table load file not found on host: '{load_qtable}'.")

    # 7. Optional WSL preflight timeout override
    if "wsl_preflight_timeout" in config and config["wsl_preflight_timeout"] is not None:
        pf_t = config["wsl_preflight_timeout"]
        if (
            isinstance(pf_t, bool)
            or not isinstance(pf_t, (int, float))
            or float(pf_t) < MIN_WSL_PREFLIGHT_TIMEOUT_SECONDS
            or float(pf_t) > MAX_WSL_PREFLIGHT_TIMEOUT_SECONDS
        ):
            issues.append(
                f"WSL preflight timeout must be between {MIN_WSL_PREFLIGHT_TIMEOUT_SECONDS}s "
                f"and {MAX_WSL_PREFLIGHT_TIMEOUT_SECONDS}s (received {pf_t})."
            )

    return (len(issues) == 0, issues)


# ---------------------------------------------------------------------------
# Command Construction
# ---------------------------------------------------------------------------
def build_ns3_cli_command(
    config: Dict[str, Any],
    wsl_topology_path: str,
    executable: str = DEFAULT_NS3_EXECUTABLE
) -> List[str]:
    """
    Builds the safe subprocess argument list for WSL invocation.
    Never uses shell=True.
    """
    packet_count = config.get("packet_count")
    packet_interval = config.get("packet_interval")
    raw_sim_stop = float(config.get("sim_duration", 60.0))
    sim_stop = compute_sufficient_sim_duration(packet_count, packet_interval, raw_sim_stop)

    run_number = int(config.get("seed", 10))
    rl_weight = float(config.get("rl_weight", 0.4))
    use_16_states = "true" if config.get("use_16_states", True) else "false"
    continuous_learning = "true" if config.get("continuous_learning", True) else "false"
    self_healing = "true" if config.get("self_healing", True) else "false"
    traffic_load = str(config.get("traffic_load", "normal")).lower()

    cmd = [
        "wsl", "-e",
        executable,
        "--scenario=custom",
        f"--customTopologyPath={wsl_topology_path}",
        f"--simStop={sim_stop}",
        f"--runNumber={run_number}",
        f"--rlWeight={rl_weight}",
        f"--use16States={use_16_states}",
        f"--continuousLearning={continuous_learning}",
        f"--selfHealing={self_healing}",
        f"--trafficLoad={traffic_load}"
    ]

    if packet_count is not None and int(packet_count) > 0:
        cmd.append(f"--packetCount={int(packet_count)}")

    if packet_interval is not None and float(packet_interval) > 0.0:
        cmd.append(f"--packetInterval={float(packet_interval)}")

    # Optional routing protocol (comparison baselines: dbr / eedbr / flooding)
    routing = str(config.get("routing", "vbf")).lower()
    if routing in ("vbf", "dbr", "eedbr", "flooding") and routing != "vbf":
        cmd.append(f"--routing={routing}")

    # Optional transmission range override
    if "range" in config and isinstance(config["range"], (int, float)) and config["range"] > 0:
        cmd.append(f"--range={float(config['range'])}")

    # Optional Q-table load
    load_qtable = config.get("load_qtable_path", "")
    if load_qtable and os.path.isfile(load_qtable):
        cmd.append(f"--loadQTablePath={win_to_wsl_path(load_qtable)}")

    # Optional Q-table save
    save_qtable = config.get("save_qtable_path", "")
    if save_qtable:
        cmd.append(f"--saveQTablePath={win_to_wsl_path(save_qtable)}")

    return cmd


# ---------------------------------------------------------------------------
# Runner Execution Preparation & Orchestration
# ---------------------------------------------------------------------------
def _prepare_simulation_run(
    topology: Union[NetworkGraph, str],
    config: Optional[Dict[str, Any]] = None,
    run_label: str = "aquanet_v2",
    output_base_dir: str = DEFAULT_RUNS_DIR,
    executable_path: str = DEFAULT_NS3_EXECUTABLE,
    skip_wsl_check: bool = False,
    wsl_preflight_timeout: Optional[float] = None
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Validates configuration, prepares output directories, exports topology,
    performs preflight checks, and constructs the CLI command.
    """
    start_time = time.time()
    cfg = dict(config or {})

    # 1. Concurrency Check
    if is_simulation_running():
        return False, "Another NS-3 simulation process is currently running. Please wait for it to complete.", {
            "status": "BUSY",
            "output_dir": "",
            "log_path": "",
            "config_path": "",
            "command_path": "",
            "topology_path": "",
            "command": [],
            "exit_code": None,
            "duration_seconds": 0.0,
            "stdout": ""
        }

    # 2. Config Validation
    cfg_valid, cfg_issues = validate_runner_config(cfg)
    if not cfg_valid:
        return False, "Configuration validation failed: " + "; ".join(cfg_issues), {
            "status": "VALIDATION_ERROR",
            "output_dir": "",
            "log_path": "",
            "config_path": "",
            "command_path": "",
            "topology_path": "",
            "command": [],
            "exit_code": None,
            "duration_seconds": 0.0,
            "stdout": ""
        }

    # 3. Create Unique Output Directory (Never overwrites)
    out_dir = get_unique_run_dir(output_base_dir, run_label=run_label)
    log_path = os.path.join(out_dir, "simulation.log")
    config_path = os.path.join(out_dir, "run_config.json")
    command_path = os.path.join(out_dir, "command.txt")
    topo_save_path = os.path.join(out_dir, "topology_used.json")

    # 4. Topology Ingestion / Export
    active_source_id = cfg.get("source_node_id")
    exported_source_id = active_source_id
    exported_sink_id = cfg.get("sink_node_id")
    exported_failures: Dict[str, Any] = {}

    # Same safeguard here: a graph object from before a code reload is a different class, so convert it.
    if not isinstance(topology, (NetworkGraph, str)) and hasattr(topology, "to_dict") and hasattr(topology, "nodes"):
        topology = NetworkGraph.from_dict(topology.to_dict())
    if isinstance(topology, NetworkGraph):
        export_ok, export_msg, _, warnings = export_graph_to_ns3_json(
            topology,
            topo_save_path,
            scale_xy=cfg.get("scale_xy", 1.0),
            max_depth=cfg.get("max_depth", 100.0),
            z_mode=cfg.get("z_mode", "elevation"),
            active_source_id=active_source_id
        )
        if not export_ok:
            return False, f"Topology export failed: {export_msg}", {
                "status": "VALIDATION_ERROR",
                "output_dir": out_dir,
                "log_path": "",
                "config_path": "",
                "command_path": "",
                "topology_path": "",
                "command": [],
                "exit_code": None,
                "duration_seconds": time.time() - start_time,
                "stdout": ""
            }
        final_topo_path = topo_save_path
        srcs = topology.get_source_nodes()
        snks = topology.get_sink_nodes()
        if exported_source_id is None and srcs:
            exported_source_id = srcs[0].id
        if exported_sink_id is None and snks:
            exported_sink_id = snks[0].id
        fc = getattr(topology, "failure_config", None)
        if fc:
            exported_failures = fc.to_dict()
    elif isinstance(topology, str):
        val_ok, val_msg, _ = validate_ns3_topology_json_file(topology)
        if not val_ok:
            return False, f"Topology JSON validation failed: {val_msg}", {
                "status": "VALIDATION_ERROR",
                "output_dir": out_dir,
                "log_path": "",
                "config_path": "",
                "command_path": "",
                "topology_path": topology,
                "command": [],
                "exit_code": None,
                "duration_seconds": time.time() - start_time,
                "stdout": ""
            }
        # Copy to output directory for permanent provenance
        try:
            with open(topology, "r", encoding="utf-8") as f_in, open(topo_save_path, "w", encoding="utf-8") as f_out:
                f_out.write(f_in.read())
            final_topo_path = topo_save_path
        except Exception:
            final_topo_path = topology
    else:
        return False, f"Invalid topology argument type: {type(topology)}. Expected NetworkGraph or str filepath.", {
            "status": "VALIDATION_ERROR",
            "output_dir": out_dir,
            "log_path": "",
            "config_path": "",
            "command_path": "",
            "topology_path": "",
            "command": [],
            "exit_code": None,
            "duration_seconds": time.time() - start_time,
            "stdout": ""
        }

    # 5. Preflight Environment Checks (unless explicitly skipped)
    if not skip_wsl_check:
        eff_preflight_timeout = (
            wsl_preflight_timeout
            if wsl_preflight_timeout is not None
            else cfg.get("wsl_preflight_timeout")
        )
        wsl_ok, wsl_msg = check_wsl_availability(timeout_seconds=eff_preflight_timeout)
        if not wsl_ok:
            return False, f"WSL Environment Error: {wsl_msg}", {
                "status": "EXECUTION_ERROR",
                "output_dir": out_dir,
                "log_path": "",
                "config_path": "",
                "command_path": "",
                "topology_path": final_topo_path,
                "command": [],
                "exit_code": None,
                "duration_seconds": time.time() - start_time,
                "stdout": ""
            }

        bin_ok, bin_msg = check_ns3_binary_in_wsl(
            executable_path,
            timeout_seconds=eff_preflight_timeout
        )
        if not bin_ok:
            err_prefix = "WSL Environment Error" if bin_msg.startswith("WSL") else "NS-3 Executable Error"
            return False, f"{err_prefix}: {bin_msg}", {
                "status": "EXECUTION_ERROR",
                "output_dir": out_dir,
                "log_path": "",
                "config_path": "",
                "command_path": "",
                "topology_path": final_topo_path,
                "command": [],
                "exit_code": None,
                "duration_seconds": time.time() - start_time,
                "stdout": ""
            }

    # 6. Save Run Configuration Metadata (including Part E experiment fields)
    wsl_topo_path = win_to_wsl_path(final_topo_path)
    effective_sim_duration = compute_sufficient_sim_duration(
        cfg.get("packet_count"),
        cfg.get("packet_interval"),
        float(cfg.get("sim_duration", 60.0))
    )
    rl_learning_mode = "Continuous Online Learning" if cfg.get("continuous_learning", True) else "Pretrained Frozen Evaluation"
    init_qtable_prov = (
        os.path.basename(cfg.get("load_qtable_path", ""))
        if cfg.get("load_qtable_path")
        else ("Zero-Initialized Table" if cfg.get("continuous_learning", True) else "Default Pretrained")
    )
    run_meta = {
        "timestamp": datetime.now().isoformat(),
        "label": run_label,
        "executable": executable_path,
        "topology_host_path": final_topo_path,
        "topology_wsl_path": wsl_topo_path,
        "config": cfg,
        "experiment": {
            "requested_packet_count": cfg.get("packet_count"),
            "packet_interval": cfg.get("packet_interval"),
            "effective_sim_duration": effective_sim_duration,
            "source_node_id": exported_source_id,
            "sink_node_id": exported_sink_id,
            "initial_route_mode": cfg.get("initial_route_mode", "auto"),
            "requested_manual_route": cfg.get("requested_initial_route") if cfg.get("initial_route_mode") == "manual" else None,
            "failure_conditions": exported_failures,
            "rl_learning_mode": rl_learning_mode,
            "initial_qtable_provenance": init_qtable_prov
        }
    }
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(run_meta, f, indent=2)

    # 7. Construct Subprocess CLI Command
    cmd = build_ns3_cli_command(cfg, wsl_topo_path, executable=executable_path)

    return True, "OK", {
        "out_dir": out_dir,
        "log_path": log_path,
        "config_path": config_path,
        "command_path": command_path,
        "topology_path": final_topo_path,
        "cmd": cmd,
        "cfg": cfg,
        "start_time": start_time
    }


def start_ns3_simulation_async(
    topology: Union[NetworkGraph, str],
    config: Optional[Dict[str, Any]] = None,
    run_label: str = "aquanet_v2",
    output_base_dir: str = DEFAULT_RUNS_DIR,
    executable_path: str = DEFAULT_NS3_EXECUTABLE,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    skip_wsl_check: bool = False,
    wsl_preflight_timeout: Optional[float] = None
) -> Tuple[bool, str, Optional[SimulationRunContext]]:
    """
    Spawns the NS-3 simulation in a non-blocking background thread.
    Streams logs line-by-line with autoflush to simulation.log.
    Returns (success, message, context).
    """
    global _active_context
    ok, msg, prep = _prepare_simulation_run(
        topology=topology,
        config=config,
        run_label=run_label,
        output_base_dir=output_base_dir,
        executable_path=executable_path,
        skip_wsl_check=skip_wsl_check,
        wsl_preflight_timeout=wsl_preflight_timeout
    )
    if not ok:
        return False, msg, None

    run_id = os.path.basename(prep["out_dir"])
    context = SimulationRunContext(
        run_id=run_id,
        output_dir=prep["out_dir"],
        log_path=prep["log_path"],
        config_path=prep["config_path"],
        command_path=prep["command_path"],
        topology_path=prep["topology_path"],
        command=prep["cmd"]
    )

    with _context_lock:
        _active_context = context

    def _worker():
        try:
            with open(context.log_path, "w", encoding="utf-8") as f_log:
                with _sim_lock:
                    proc = subprocess.Popen(
                        context.command,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        bufsize=1
                    )
                    with context._lock:
                        context.process = proc
                        context.pid = proc.pid
                        context.status = STATUS_RUNNING

                while True:
                    if context._stop_event.is_set():
                        break

                    if (time.time() - context.start_time) > timeout_seconds:
                        with context._lock:
                            context.status = STATUS_TIMEOUT
                            context.error_message = f"Simulation timed out after {timeout_seconds}s limit."
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        f_log.write(f"\n[TIMEOUT] Simulation terminated by runner after exceeding {timeout_seconds}s limit.\n")
                        f_log.flush()
                        break

                    line = proc.stdout.readline() if proc.stdout else ""
                    if line:
                        f_log.write(line)
                        f_log.flush()
                        with context._lock:
                            context.lines_written += 1
                    else:
                        if proc.poll() is not None:
                            break
                        time.sleep(0.01)

                if context._stop_event.is_set():
                    try:
                        proc.terminate()
                        try:
                            proc.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    except Exception:
                        pass
                    f_log.write("\n[CANCELLED] Simulation was cancelled by user.\n")
                    f_log.flush()
                    with context._lock:
                        context.status = STATUS_CANCELLED
                        context.exit_code = proc.poll()
                else:
                    if proc.stdout:
                        remaining = proc.stdout.read()
                        if remaining:
                            f_log.write(remaining)
                            f_log.flush()
                            with context._lock:
                                context.lines_written += remaining.count("\n")
                    exit_code = proc.poll()
                    with context._lock:
                        context.exit_code = exit_code
                        if context.status not in (STATUS_TIMEOUT, STATUS_CANCELLED):
                            if exit_code == 0:
                                context.status = STATUS_COMPLETED
                            else:
                                context.status = STATUS_FAILED
                                context.error_message = f"NS-3 simulation exited with code {exit_code}."
        except Exception as e:
            with context._lock:
                context.status = STATUS_EXECUTION_ERROR
                context.error_message = f"Subprocess exception: {str(e)}"
            try:
                with open(context.log_path, "a", encoding="utf-8") as f_log:
                    f_log.write(f"\n[RUNNER-EXCEPTION] {context.error_message}\n")
            except Exception:
                pass
        finally:
            with context._lock:
                context.end_time = time.time()
            try:
                with open(context.command_path, "w", encoding="utf-8") as f_cmd:
                    f_cmd.write(" ".join(context.command) + "\n\n")
                    f_cmd.write(f"Exit Code: {context.exit_code}\n")
                    f_cmd.write(f"Duration: {context.elapsed_seconds}s\n")
                    f_cmd.write(f"Status: {context.status}\n")
                    if context.error_message:
                        f_cmd.write(f"Error Note: {context.error_message}\n")
            except Exception:
                pass

    t = threading.Thread(target=_worker, daemon=True)
    context.thread = t
    t.start()
    return True, "Simulation started asynchronously.", context


# ---------------------------------------------------------------------------
# Main Execution Runner API
# ---------------------------------------------------------------------------
def run_ns3_simulation(
    topology: Union[NetworkGraph, str],
    config: Optional[Dict[str, Any]] = None,
    run_label: str = "aquanet_v2",
    output_base_dir: str = DEFAULT_RUNS_DIR,
    executable_path: str = DEFAULT_NS3_EXECUTABLE,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    skip_wsl_check: bool = False,
    wsl_preflight_timeout: Optional[float] = None
) -> Dict[str, Any]:
    """
    Executes the verified NS-3 self-healing simulation inside WSL using the provided topology.
    Synchronous blocking execution preserving full backward compatibility.
    """
    global _active_process, _active_context
    ok, msg, prep = _prepare_simulation_run(
        topology=topology,
        config=config,
        run_label=run_label,
        output_base_dir=output_base_dir,
        executable_path=executable_path,
        skip_wsl_check=skip_wsl_check,
        wsl_preflight_timeout=wsl_preflight_timeout
    )
    if not ok:
        res = dict(prep)
        res["success"] = False
        res["message"] = msg
        return res

    start_time = prep["start_time"]
    out_dir = prep["out_dir"]
    log_path = prep["log_path"]
    config_path = prep["config_path"]
    command_path = prep["command_path"]
    final_topo_path = prep["topology_path"]
    cmd = prep["cmd"]

    run_id = os.path.basename(out_dir)
    context = SimulationRunContext(
        run_id=run_id,
        output_dir=out_dir,
        log_path=log_path,
        config_path=config_path,
        command_path=command_path,
        topology_path=final_topo_path,
        command=cmd
    )
    with _context_lock:
        _active_context = context

    stdout_text = ""
    exit_code: Optional[int] = None
    exec_status = "SUCCESS"
    error_note = ""

    try:
        with _sim_lock:
            _active_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            with context._lock:
                context.process = _active_process
                context.pid = getattr(_active_process, "pid", None)
                context.status = STATUS_RUNNING

            # Wait with configurable timeout
            stdout_text, _ = _active_process.communicate(timeout=timeout_seconds)
            exit_code = _active_process.returncode
            _active_process = None

    except subprocess.TimeoutExpired:
        if _active_process:
            _active_process.kill()
            _active_process = None
        exec_status = "TIMEOUT"
        error_note = f"Simulation timed out after {timeout_seconds} seconds."
        stdout_text += f"\n[TIMEOUT] Simulation terminated by runner after exceeding {timeout_seconds}s limit.\n"

    except Exception as e:
        _active_process = None
        exec_status = "EXECUTION_ERROR"
        error_note = f"Subprocess exception: {str(e)}"
        stdout_text += f"\n[RUNNER-EXCEPTION] {error_note}\n"

    duration = round(time.time() - start_time, 2)
    with context._lock:
        context.end_time = time.time()
        context.exit_code = exit_code
        context.lines_written = stdout_text.count("\n")
        if exec_status == "TIMEOUT":
            context.status = STATUS_TIMEOUT
        elif exit_code == 0 and exec_status == "SUCCESS":
            context.status = STATUS_COMPLETED
        else:
            context.status = STATUS_FAILED
        context.error_message = error_note

    # 9. Save Log File
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(stdout_text)

    # 10. Save Command Record
    with open(command_path, "w", encoding="utf-8") as f:
        f.write(" ".join(cmd) + "\n\n")
        f.write(f"Exit Code: {exit_code}\n")
        f.write(f"Duration: {duration}s\n")
        f.write(f"Status: {context.status}\n")
        if error_note:
            f.write(f"Error Note: {error_note}\n")

    # 11. Determine Success
    is_success = (exit_code == 0) and (exec_status == "SUCCESS")
    if not is_success and not error_note:
        error_note = f"NS-3 simulation exited with non-zero return code {exit_code}."

    return {
        "success": is_success,
        "status": exec_status if is_success else ("EXECUTION_ERROR" if exec_status == "SUCCESS" else exec_status),
        "message": "Simulation executed successfully." if is_success else error_note,
        "output_dir": out_dir,
        "log_path": log_path,
        "config_path": config_path,
        "command_path": command_path,
        "topology_path": final_topo_path,
        "command": cmd,
        "exit_code": exit_code,
        "duration_seconds": duration,
        "stdout": stdout_text
    }

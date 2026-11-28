"""
ns3_runner.py - NS-3 Simulation Runner for AquaNet Dashboard.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Dashboard ↔ NS-3 WSL Execution Bridge

Invokes the validated NS-3.41 self-healing simulation executable inside WSL,
passing user-configured topology, RL parameters, and Q-table paths.
"""

import os
import re
import json
import subprocess
import threading
import time
from datetime import datetime
from typing import Dict, Any, Tuple, Optional, List

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NS3_EXECUTABLE = "/home/gautam/ns3_p10_out/scratch/ns3.41-self-healing-verify-default"

# Base directory for simulation outputs (relative to project root)
_DASHBOARD_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_DASHBOARD_DIR)
SIMULATION_OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "results_p10_recovery", "dashboard_runs")

# Valid parameter ranges
VALID_RL_WEIGHTS = [0.08, 0.10, 0.12, 0.15, 0.20, 0.25]
MIN_SIM_DURATION = 10.0
MAX_SIM_DURATION = 500.0
MIN_TRAFFIC_INTERVAL = 0.5
MAX_TRAFFIC_INTERVAL = 20.0
MIN_SEED = 1
MAX_SEED = 9999

# Concurrency lock: only one simulation at a time
_sim_lock = threading.Lock()
_active_sim: Optional[subprocess.Popen] = None


# ---------------------------------------------------------------------------
# Path Conversion Utilities
# ---------------------------------------------------------------------------
def win_to_wsl_path(win_path: str) -> str:
    """
    Converts a Windows path to its WSL equivalent.
    e.g. C:\\Users\\Gautam\\file.json -> /mnt/c/Users/Gautam/file.json
    """
    # Normalize separators
    p = win_path.replace("\\", "/")
    # Match drive letter pattern
    m = re.match(r"^([A-Za-z]):/(.*)$", p)
    if m:
        drive = m.group(1).lower()
        rest = m.group(2)
        return f"/mnt/{drive}/{rest}"
    return p


def get_run_output_dir(run_label: str = None) -> str:
    """
    Creates and returns a timestamped output directory for this simulation run.
    Never overwrites existing directories.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if run_label:
        safe_label = re.sub(r"[^a-zA-Z0-9_\-]", "_", run_label.strip())[:40]
        dirname = f"run_{timestamp}_{safe_label}"
    else:
        dirname = f"run_{timestamp}"
    
    out_dir = os.path.join(SIMULATION_OUTPUT_DIR, dirname)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


# ---------------------------------------------------------------------------
# Input Validation
# ---------------------------------------------------------------------------
def validate_simulation_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Validates all user-provided simulation parameters before execution.
    Returns (is_valid, list_of_issues).
    """
    issues = []

    # Topology path
    topo_path = config.get("topology_path", "")
    if not topo_path:
        issues.append("No custom topology JSON path specified.")
    elif not os.path.isfile(topo_path):
        issues.append(f"Topology JSON file not found: {topo_path}")
    else:
        # Quick JSON validation
        try:
            with open(topo_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if "nodes" not in data or "source_id" not in data or "sink_id" not in data:
                issues.append("Topology JSON missing required keys (nodes, source_id, sink_id).")
            elif len(data.get("nodes", [])) < 2:
                issues.append("Topology must have at least 2 nodes (Source + Sink).")
        except json.JSONDecodeError as e:
            issues.append(f"Invalid JSON in topology file: {e}")

    # Simulation duration
    sim_dur = config.get("sim_duration", 75.0)
    if not isinstance(sim_dur, (int, float)) or sim_dur < MIN_SIM_DURATION or sim_dur > MAX_SIM_DURATION:
        issues.append(f"Simulation duration must be between {MIN_SIM_DURATION} and {MAX_SIM_DURATION} seconds.")

    # Traffic interval (mapped to load)
    traffic_interval = config.get("traffic_interval", 3.0)
    if not isinstance(traffic_interval, (int, float)) or traffic_interval < MIN_TRAFFIC_INTERVAL or traffic_interval > MAX_TRAFFIC_INTERVAL:
        issues.append(f"Traffic interval must be between {MIN_TRAFFIC_INTERVAL} and {MAX_TRAFFIC_INTERVAL} seconds.")

    # Random seed
    seed = config.get("seed", 1)
    if not isinstance(seed, int) or seed < MIN_SEED or seed > MAX_SEED:
        issues.append(f"Random seed must be an integer between {MIN_SEED} and {MAX_SEED}.")

    # RL weight
    rl_weight = config.get("rl_weight", 0.08)
    if not isinstance(rl_weight, (int, float)) or rl_weight < 0.0 or rl_weight > 1.0:
        issues.append("RL weight must be between 0.0 and 1.0.")

    # State model
    use_16_states = config.get("use_16_states", True)
    if not isinstance(use_16_states, bool):
        issues.append("State model selection must be boolean (16-state or 8-state).")

    # Continuous learning
    continuous_learning = config.get("continuous_learning", True)
    if not isinstance(continuous_learning, bool):
        issues.append("Training/Evaluation mode must be boolean.")

    # Q-table load path (optional)
    qtable_load = config.get("qtable_load_path", "")
    if qtable_load and not os.path.isfile(qtable_load):
        issues.append(f"Q-table load file not found: {qtable_load}")

    # Q-table save path (optional) - check parent dir exists
    qtable_save = config.get("qtable_save_path", "")
    if qtable_save:
        parent = os.path.dirname(os.path.abspath(qtable_save))
        if not os.path.isdir(parent):
            issues.append(f"Q-table save directory does not exist: {parent}")
        # Never overwrite existing Q-tables silently
        if os.path.exists(qtable_save):
            issues.append(f"Q-table save path already exists (will not overwrite): {qtable_save}")

    return (len(issues) == 0, issues)


# ---------------------------------------------------------------------------
# Command Construction
# ---------------------------------------------------------------------------
def build_ns3_command(config: Dict[str, Any], output_dir: str) -> List[str]:
    """
    Constructs the NS-3 executable command as a safe argument list.
    Never uses shell=True with user values.
    """
    topo_wsl = win_to_wsl_path(config["topology_path"])

    cmd = [
        "wsl", "-e",
        NS3_EXECUTABLE,
        f"--scenario=custom",
        f"--customTopologyPath={topo_wsl}",
        f"--simStop={float(config.get('sim_duration', 75.0))}",
        f"--runNumber={int(config.get('seed', 1))}",
        f"--rlWeight={float(config.get('rl_weight', 0.08))}",
        f"--use16States={'true' if config.get('use_16_states', True) else 'false'}",
        f"--continuousLearning={'true' if config.get('continuous_learning', True) else 'false'}",
        f"--selfHealing=true",
    ]

    # Traffic load mapping: interval <= 2.0s → high, else normal
    traffic_interval = config.get("traffic_interval", 3.0)
    traffic_load = "high" if traffic_interval <= 2.0 else "normal"
    cmd.append(f"--trafficLoad={traffic_load}")

    # Q-table load path
    qtable_load = config.get("qtable_load_path", "")
    if qtable_load and os.path.isfile(qtable_load):
        cmd.append(f"--loadQTablePath={win_to_wsl_path(qtable_load)}")

    # Q-table save path
    qtable_save = config.get("qtable_save_path", "")
    if qtable_save:
        cmd.append(f"--saveQTablePath={win_to_wsl_path(qtable_save)}")

    return cmd


# ---------------------------------------------------------------------------
# Log Parsing
# ---------------------------------------------------------------------------
def parse_simulation_log(log_text: str) -> Dict[str, Any]:
    """
    Parses NS-3 simulation stdout to extract key metrics.
    """
    metrics = {
        "source_tx": 0,
        "sink_rx": 0,
        "unique_pdr": 0.0,
        "node_failures": [],
        "rl_decisions": 0,
        "fault_detections": 0,
        "q_table_saved": False,
        "q_table_loaded": False,
        "bypass_events": 0,
        "errors": [],
        "state_model": "unknown",
        "rl_weight": 0.0,
    }

    for line in log_text.splitlines():
        # Source transmissions
        if "[SOURCE-TX]" in line:
            metrics["source_tx"] += 1

        # Sink receptions
        if "[SINK-RX]" in line:
            metrics["sink_rx"] += 1

        # RL decisions
        if "[RL-DECISION]" in line or "[RL-SELECT]" in line or "[SELF-HEAL-REROUTE]" in line:
            metrics["rl_decisions"] += 1

        # Fault detections
        if "[RL-FAULT-DETECT]" in line or "[FAULT-INJECT]" in line:
            metrics["fault_detections"] += 1

        # Node failures
        m_fail = re.search(r"\[FAULT-INJECT\].*?NodeAddr[= ]+(\d+)", line, re.IGNORECASE)
        if not m_fail:
            m_fail = re.search(r"\[FAIL-NODE\].*?addr[= ]+(\d+)", line, re.IGNORECASE)
        if m_fail:
            metrics["node_failures"].append(int(m_fail.group(1)))

        # Q-table I/O
        if "[SAVE-QTABLE]" in line or "[Q-TABLE-SAVED]" in line or "SaveQTable" in line:
            metrics["q_table_saved"] = True
        if "[LOAD-QTABLE]" in line or "[Q-TABLE-LOADED]" in line or "LoadQTable" in line:
            metrics["q_table_loaded"] = True

        # Bypass events
        if "[RL-BYPASS]" in line or "bypass" in line.lower():
            metrics["bypass_events"] += 1

        # Custom topology errors
        if "[CUSTOM-TOPO-ERROR]" in line:
            metrics["errors"].append(line.strip())

        # State model detection
        if "use16States=true" in line or "16-state" in line.lower():
            metrics["state_model"] = "16-state"
        elif "use16States=false" in line or "8-state" in line.lower():
            metrics["state_model"] = "8-state"

        # RL weight detection
        m_rlw = re.search(r"rlWeight[= ]+([0-9.]+)", line)
        if m_rlw:
            try:
                metrics["rl_weight"] = float(m_rlw.group(1))
            except ValueError:
                pass

    # Compute PDR
    if metrics["source_tx"] > 0:
        metrics["unique_pdr"] = round(100.0 * metrics["sink_rx"] / metrics["source_tx"], 2)

    return metrics


# ---------------------------------------------------------------------------
# Simulation Execution
# ---------------------------------------------------------------------------
def is_simulation_running() -> bool:
    """Returns True if a simulation is currently executing."""
    global _active_sim
    if _active_sim is not None and _active_sim.poll() is None:
        return True
    return False


def run_simulation(config: Dict[str, Any], run_label: str = None) -> Dict[str, Any]:
    """
    Executes an NS-3 simulation synchronously.
    
    Returns a result dict with:
      - success: bool
      - message: str  
      - output_dir: str (path to logs and outputs)
      - metrics: dict (parsed simulation results)
      - command: list (the exact command used)
      - duration_seconds: float
      - log_path: str
      - config_path: str
    """
    global _active_sim

    # 1. Check concurrency
    if is_simulation_running():
        return {
            "success": False,
            "message": "A simulation is already running. Please wait for it to complete.",
            "output_dir": "",
            "metrics": {},
            "command": [],
            "duration_seconds": 0.0,
            "log_path": "",
            "config_path": ""
        }

    # 2. Validate inputs
    is_valid, issues = validate_simulation_config(config)
    if not is_valid:
        return {
            "success": False,
            "message": "Validation failed:\n• " + "\n• ".join(issues),
            "output_dir": "",
            "metrics": {},
            "command": [],
            "duration_seconds": 0.0,
            "log_path": "",
            "config_path": ""
        }

    # 3. Create output directory
    output_dir = get_run_output_dir(run_label)

    # 4. Save run configuration
    config_path = os.path.join(output_dir, "run_config.json")
    run_meta = {
        "timestamp": datetime.now().isoformat(),
        "label": run_label or "unlabeled",
        "config": {k: str(v) if not isinstance(v, (int, float, bool, list, dict, type(None))) else v
                   for k, v in config.items()},
    }
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(run_meta, f, indent=2)

    # 5. Build command
    cmd = build_ns3_command(config, output_dir)

    # 6. Execute
    log_path = os.path.join(output_dir, "simulation.log")
    start_time = time.time()

    try:
        with _sim_lock:
            _active_sim = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace"
            )

            # Capture output
            stdout_text, _ = _active_sim.communicate(timeout=300)  # 5 min max
            exit_code = _active_sim.returncode
            _active_sim = None

    except subprocess.TimeoutExpired:
        if _active_sim:
            _active_sim.kill()
            _active_sim = None
        elapsed = time.time() - start_time
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("[TIMEOUT] Simulation exceeded 300 second limit.\n")
        return {
            "success": False,
            "message": "Simulation timed out after 300 seconds.",
            "output_dir": output_dir,
            "metrics": {},
            "command": cmd,
            "duration_seconds": elapsed,
            "log_path": log_path,
            "config_path": config_path
        }
    except Exception as e:
        _active_sim = None
        elapsed = time.time() - start_time
        error_msg = str(e)
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(f"[EXECUTION-ERROR] {error_msg}\n")
        return {
            "success": False,
            "message": f"Execution error: {error_msg}",
            "output_dir": output_dir,
            "metrics": {},
            "command": cmd,
            "duration_seconds": elapsed,
            "log_path": log_path,
            "config_path": config_path
        }

    elapsed = time.time() - start_time

    # 7. Save log
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(stdout_text or "")

    # 8. Save command record
    cmd_path = os.path.join(output_dir, "command.txt")
    with open(cmd_path, "w", encoding="utf-8") as f:
        f.write(" ".join(cmd) + "\n")
        f.write(f"\nExit code: {exit_code}\n")
        f.write(f"Duration: {elapsed:.2f}s\n")

    # 9. Parse metrics
    metrics = parse_simulation_log(stdout_text or "")

    # 10. Save parsed metrics
    metrics_path = os.path.join(output_dir, "parsed_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    success = (exit_code == 0) and len(metrics["errors"]) == 0

    return {
        "success": success,
        "message": "Simulation completed successfully." if success else f"Simulation exited with code {exit_code}.",
        "output_dir": output_dir,
        "metrics": metrics,
        "command": cmd,
        "duration_seconds": round(elapsed, 2),
        "log_path": log_path,
        "config_path": config_path,
        "exit_code": exit_code
    }


# ---------------------------------------------------------------------------
# Q-Table File Management
# ---------------------------------------------------------------------------
def list_available_qtables() -> List[Dict[str, Any]]:
    """
    Scans the simulation output directory for saved Q-table files.
    Returns list of dicts with path, label, timestamp info.
    """
    qtables = []
    
    # Search in dashboard_runs
    if os.path.isdir(SIMULATION_OUTPUT_DIR):
        for run_dir in sorted(os.listdir(SIMULATION_OUTPUT_DIR), reverse=True):
            run_path = os.path.join(SIMULATION_OUTPUT_DIR, run_dir)
            if not os.path.isdir(run_path):
                continue
            for fname in os.listdir(run_path):
                if fname.endswith(".qtable") or fname.endswith("_qtable.txt") or "qtable" in fname.lower():
                    fp = os.path.join(run_path, fname)
                    stat = os.stat(fp)
                    qtables.append({
                        "path": fp,
                        "filename": fname,
                        "run_dir": run_dir,
                        "size_bytes": stat.st_size,
                        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                    })

    # Also check project-root level qtable files
    for fname in os.listdir(_PROJECT_ROOT):
        if ("qtable" in fname.lower()) and os.path.isfile(os.path.join(_PROJECT_ROOT, fname)):
            fp = os.path.join(_PROJECT_ROOT, fname)
            stat = os.stat(fp)
            qtables.append({
                "path": fp,
                "filename": fname,
                "run_dir": "(project root)",
                "size_bytes": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            })

    return qtables


def list_simulation_runs() -> List[Dict[str, Any]]:
    """
    Lists all past simulation runs with their metadata.
    """
    runs = []
    if not os.path.isdir(SIMULATION_OUTPUT_DIR):
        return runs

    for run_dir in sorted(os.listdir(SIMULATION_OUTPUT_DIR), reverse=True):
        run_path = os.path.join(SIMULATION_OUTPUT_DIR, run_dir)
        if not os.path.isdir(run_path):
            continue

        has_log = os.path.isfile(os.path.join(run_path, "simulation.log"))
        if not has_log:
            continue

        run_info = {
            "dirname": run_dir,
            "path": run_path,
            "has_log": True,
            "has_metrics": os.path.isfile(os.path.join(run_path, "parsed_metrics.json")),
            "has_config": os.path.isfile(os.path.join(run_path, "run_config.json")),
        }

        # Load config if available
        cfg_path = os.path.join(run_path, "run_config.json")
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg_data = json.load(f)
                run_info["timestamp"] = cfg_data.get("timestamp", "")
                run_info["label"] = cfg_data.get("label", "")
            except Exception:
                run_info["timestamp"] = ""
                run_info["label"] = ""

        # Load metrics if available
        met_path = os.path.join(run_path, "parsed_metrics.json")
        if os.path.isfile(met_path):
            try:
                with open(met_path, "r", encoding="utf-8") as f:
                    run_info["metrics"] = json.load(f)
            except Exception:
                run_info["metrics"] = {}

        runs.append(run_info)

    return runs

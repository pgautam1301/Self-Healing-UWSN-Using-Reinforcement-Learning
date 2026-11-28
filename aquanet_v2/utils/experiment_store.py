"""
experiment_store.py - Persistent Immutable Simulation History & Route Analysis Store for AquaNet v2.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Step 8.2.3 Detailed Simulation Results & Route Replay

Provides persistent, atomic, serial-numbered storage for user-confirmed NS-3 simulations,
strictly preserving original topologies, configurations, logs, Q-tables, energy records,
metrics, and chronological events across Streamlit restarts.
"""

import os
import re
import json
import shutil
import threading
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

try:
    from models.uwsn_graph import NetworkGraph
    from utils.ns3_results_parser import (
        NS3LogParser,
        reconstruct_q_table_from_updates,
        extract_observed_routes,
        METRIC_UNAVAILABLE,
        METRIC_CALCULATED,
        METRIC_REPORTED,
    )
    from utils.rl_state_decoder import ACTION_NAMES
except ImportError:
    from aquanet_v2.models.uwsn_graph import NetworkGraph
    from aquanet_v2.utils.ns3_results_parser import (
        NS3LogParser,
        reconstruct_q_table_from_updates,
        extract_observed_routes,
        METRIC_UNAVAILABLE,
        METRIC_CALCULATED,
        METRIC_REPORTED,
    )
    from aquanet_v2.utils.rl_state_decoder import ACTION_NAMES

_UTILS_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_UTILS_DIR)
DEFAULT_SAVED_SIMS_DIR = os.path.join(_APP_DIR, "saved_simulations")

_store_lock = threading.Lock()
_MANIFEST_FILENAME = "experiment_manifest.json"
_COUNTER_FILENAME = "serial_counter.json"
_ACTION_LABELS = {0: "FORWARD", 1: "DEFER", 2: "AVOID"}


def format_serial_label(serial_number: int) -> str:
    """Formats integer serial number into Simulation #001, #002, ..."""
    return f"Simulation #{int(serial_number):03d}"


def normalize_simulation_status(sim_result: Optional[Dict[str, Any]]) -> str:
    """Normalizes runner status into Completed, Failed, or Cancelled."""
    if not sim_result:
        return "Failed"
    raw_status = str(sim_result.get("status", "")).upper()
    if raw_status == "CANCELLED":
        return "Cancelled"
    if sim_result.get("success") or raw_status in ("SUCCESS", "COMPLETED"):
        return "Completed"
    return "Failed"


def _ensure_store_dir(store_dir: str) -> None:
    os.makedirs(store_dir, exist_ok=True)


def _scan_highest_serial(store_dir: str) -> int:
    if not os.path.isdir(store_dir):
        return 0
    highest = 0
    for entry in os.listdir(store_dir):
        ep = os.path.join(store_dir, entry)
        if not os.path.isdir(ep):
            continue
        manifest_path = os.path.join(ep, _MANIFEST_FILENAME)
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                highest = max(highest, int(data.get("serial_number", 0)))
                continue
            except Exception:
                pass
        m = re.match(r"^sim_(\d+)", entry)
        if m:
            highest = max(highest, int(m.group(1)))
    return highest


def _allocate_next_serial(store_dir: str) -> int:
    _ensure_store_dir(store_dir)
    counter_path = os.path.join(store_dir, _COUNTER_FILENAME)
    stored_last = 0
    if os.path.isfile(counter_path):
        try:
            with open(counter_path, "r", encoding="utf-8") as f:
                stored_last = int(json.load(f).get("last_serial", 0))
        except Exception:
            stored_last = 0
    disk_highest = _scan_highest_serial(store_dir)
    next_serial = max(stored_last, disk_highest) + 1
    tmp_counter = counter_path + ".tmp"
    with open(tmp_counter, "w", encoding="utf-8") as f:
        json.dump({"last_serial": next_serial}, f, indent=2)
    os.replace(tmp_counter, counter_path)
    return next_serial


def _build_container_map(
    topology_dict: Optional[Dict[str, Any]] = None,
    run_dir: Optional[str] = None
) -> Dict[int, int]:
    cmap: Dict[int, int] = {}
    if run_dir:
        topo_used = os.path.join(run_dir, "topology_used.json")
        if os.path.isfile(topo_used):
            try:
                with open(topo_used, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                for idx, n in enumerate(raw.get("nodes", [])):
                    c_idx = int(n.get("container_index", idx))
                    nid = int(n.get("id", c_idx))
                    cmap[c_idx] = nid
            except Exception:
                pass
    if not cmap and topology_dict:
        nodes = list(topology_dict.get("nodes", []))
        srcs = [n for n in nodes if str(n.get("role", "")).lower() == "source"]
        snks = [n for n in nodes if str(n.get("role", "")).lower() == "sink"]
        others = sorted(
            [n for n in nodes if str(n.get("role", "")).lower() not in ("source", "sink")],
            key=lambda x: int(x.get("id", 0))
        )
        ordered = srcs[:1] + others + snks[:1]
        for idx, n in enumerate(ordered):
            if n.get("id") is not None:
                cmap[idx] = int(n["id"])
    return cmap


def resolve_node_identifier(
    raw_val: Any,
    container_map: Optional[Dict[int, int]] = None,
    known_node_ids: Optional[set] = None
) -> Optional[int]:
    if raw_val is None:
        return None
    try:
        ival = int(raw_val)
    except (ValueError, TypeError):
        return None
    if container_map and ival in container_map:
        return int(container_map[ival])
    if container_map and str(ival) in container_map:
        return int(container_map[str(ival)])
    if known_node_ids and ival in known_node_ids:
        return ival
    return ival


def _normalize_q_table_dict(raw_qt: Optional[Dict[Any, Dict[str, float]]]) -> Dict[str, Dict[str, float]]:
    norm: Dict[str, Dict[str, float]] = {}
    src = raw_qt or {}
    for s in range(16):
        row = src.get(s) if s in src else src.get(str(s))
        if not isinstance(row, dict):
            row = {"FWD": 0.0, "DEF": 0.0, "AVD": 0.0}
        norm[str(s)] = {
            "FWD": float(row.get("FWD", 0.0)),
            "DEF": float(row.get("DEF", 0.0)),
            "AVD": float(row.get("AVD", 0.0)),
        }
    return norm


def _compute_per_node_qtables(
    topology_dict: Dict[str, Any],
    container_map: Dict[int, int],
    q_updates: List[Dict[str, Any]],
    initial_q_table: Optional[Dict[Any, Dict[str, float]]],
    dumped_q_table: Optional[Dict[Any, Dict[str, float]]] = None,
    dumped_node_id: Optional[int] = None,
    events: Optional[List[Dict[str, Any]]] = None
) -> Tuple[List[int], Dict[str, Dict[str, Any]]]:
    nodes = topology_dict.get("nodes", [])
    sink_ids = {int(n["id"]) for n in nodes if str(n.get("role", "")).lower() == "sink" and n.get("id") is not None}
    known_ids = {int(n["id"]) for n in nodes if n.get("id") is not None}

    participating = set()
    for n in nodes:
        if n.get("id") is not None and int(n["id"]) not in sink_ids:
            participating.add(int(n["id"]))
    for mapped in container_map.values():
        if int(mapped) not in sink_ids:
            participating.add(int(mapped))
    for u in q_updates:
        rnid = resolve_node_identifier(u.get("node_id"), container_map, known_ids)
        if rnid is not None and rnid not in sink_ids:
            participating.add(rnid)
    for ev in (events or []):
        if ev.get("event_type") in ("CANDIDATE_SELECT", "SELF_HEAL_REROUTE") and ev.get("node_id") is not None:
            nid = int(ev["node_id"])
            if nid not in sink_ids:
                participating.add(nid)

    sorted_nodes = sorted(participating)
    init_norm = _normalize_q_table_dict(initial_q_table)
    init_int_table = {int(k): v for k, v in init_norm.items()}

    node_qtables: Dict[str, Dict[str, Any]] = {}
    for nid in sorted_nodes:
        node_ups = []
        for u in q_updates:
            rnid = resolve_node_identifier(u.get("node_id"), container_map, known_ids)
            if rnid == nid:
                entry = dict(u)
                entry["resolved_node_id"] = rnid
                node_ups.append(entry)
        node_ups.sort(key=lambda u: (float(u.get("time", 0.0)), int(u.get("total_updates", 0))))

        if node_ups:
            final_mat = reconstruct_q_table_from_updates(node_ups, initial_table=init_int_table, node_id=None)
            final_norm = _normalize_q_table_dict(final_mat)
        elif dumped_q_table and dumped_node_id is not None and int(dumped_node_id) == nid:
            final_norm = _normalize_q_table_dict(dumped_q_table)
        else:
            final_norm = dict(init_norm)

        node_qtables[str(nid)] = {
            "initial": init_norm,
            "final": final_norm,
            "updates_count": len(node_ups),
            "latest_update": node_ups[-1] if node_ups else None,
        }

    return sorted_nodes, node_qtables


def _extract_dumped_node_id(log_path: Optional[str]) -> Optional[int]:
    if log_path and os.path.isfile(log_path):
        try:
            with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "=== RL Diagnostics Node" in line:
                        m = re.search(r"===\s*RL Diagnostics Node\s+(\d+)\s*===", line)
                        if m:
                            return int(m.group(1))
        except Exception:
            pass
    return None


def save_confirmed_simulation(
    graph_or_dict: Any,
    config: Optional[Dict[str, Any]],
    sim_result: Optional[Dict[str, Any]],
    parsed_data: Optional[Dict[str, Any]],
    store_dir: str = DEFAULT_SAVED_SIMS_DIR,
    initial_q_table: Optional[Dict[Any, Dict[str, float]]] = None,
    container_map: Optional[Dict[int, int]] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Permanently saves a user-confirmed completed/ended simulation as an immutable,
    serial-numbered experiment record. Never overwrites existing saved records and
    refuses incomplete/in-progress runs.
    """
    if not sim_result:
        return False, "No completed simulation result is available to save.", None

    raw_status = str(sim_result.get("status", "")).upper()
    if raw_status in ("STARTING", "RUNNING", "IDLE"):
        return False, "Cannot save an incomplete or currently running simulation.", None

    if isinstance(graph_or_dict, NetworkGraph):
        topology_dict = graph_or_dict.to_dict()
    elif isinstance(graph_or_dict, dict):
        topology_dict = json.loads(json.dumps(graph_or_dict))
    else:
        return False, "Invalid topology data; cannot save simulation.", None

    cfg = dict(config or {})
    parsed = dict(parsed_data or {})
    run_output_dir = sim_result.get("output_dir") or ""
    log_path = sim_result.get("log_path") or (os.path.join(run_output_dir, "simulation.log") if run_output_dir else "")

    # Load raw run_config / parsed artifacts cleanly when parsed_data was minimal
    if not parsed and log_path and os.path.isfile(log_path):
        parsed = NS3LogParser().parse(log_path, run_id=os.path.basename(run_output_dir))

    cmap = dict(container_map) if container_map else _build_container_map(topology_dict, run_output_dir)
    cmap_str = {str(k): int(v) for k, v in cmap.items()}

    nodes = topology_dict.get("nodes", [])
    srcs = [n for n in nodes if str(n.get("role", "")).lower() == "source"]
    snks = [n for n in nodes if str(n.get("role", "")).lower() == "sink"]
    source_id = cfg.get("source_node_id") or (srcs[0]["id"] if srcs else None)
    sink_id = cfg.get("sink_node_id") or (snks[0]["id"] if snks else None)

    events = parsed.get("events", []) or []
    rl_events = parsed.get("rl_events", []) or []
    q_updates = parsed.get("q_updates", []) or []
    cand_q_updates = parsed.get("cand_q_updates", []) or []
    node_energy = parsed.get("node_energy", {}) or {}
    metrics = parsed.get("metrics", {}) or {}
    observed_routes = parsed.get("observed_routes") or extract_observed_routes(events)
    state_visits = parsed.get("state_visits", {}) or {}
    dumped_q_table = parsed.get("q_table", {}) or {}
    dumped_node_id = _extract_dumped_node_id(log_path)

    participating_nodes, node_qtables = _compute_per_node_qtables(
        topology_dict=topology_dict,
        container_map=cmap,
        q_updates=q_updates,
        initial_q_table=initial_q_table,
        dumped_q_table=dumped_q_table,
        dumped_node_id=dumped_node_id,
        events=events
    )

    continuous_flag = bool(cfg.get("continuous_learning", True))
    load_qt_path = cfg.get("load_qtable_path", "") or ""
    learning_mode = "Continuous Online Learning" if continuous_flag else "Pretrained Frozen Evaluation"
    pretrained_identity = (
        os.path.basename(load_qt_path)
        if load_qt_path
        else ("Zero-Initialized Table" if continuous_flag else "None specified")
    )
    self_healing_mode = "Enabled" if cfg.get("self_healing", True) else "Disabled"

    with _store_lock:
        serial_number = _allocate_next_serial(store_dir)
        serial_label = format_serial_label(serial_number)
        base_run_name = os.path.basename(run_output_dir) if run_output_dir else datetime.now().strftime("run_%Y%m%d_%H%M%S")
        safe_run_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", base_run_name)[:48]
        exp_dirname = f"sim_{serial_number:03d}_{safe_run_name}"
        exp_dir = os.path.join(store_dir, exp_dirname)
        while os.path.exists(exp_dir):
            exp_dir = f"{exp_dir}_1"
        os.makedirs(exp_dir, exist_ok=False)

        # Preserve immutable copies of authentic NS-3 run artifacts
        copied_files: Dict[str, str] = {}
        if run_output_dir and os.path.isdir(run_output_dir):
            for fname in (
                "simulation.log",
                "topology_used.json",
                "run_config.json",
                "parsed_metrics.json",
                "trace_events.json",
                "command.txt",
            ):
                src_p = os.path.join(run_output_dir, fname)
                if os.path.isfile(src_p):
                    dst_p = os.path.join(exp_dir, fname)
                    shutil.copy2(src_p, dst_p)
                    copied_files[fname] = fname

        # If simulation.log was stored outside output_dir, copy it too
        if "simulation.log" not in copied_files and log_path and os.path.isfile(log_path):
            shutil.copy2(log_path, os.path.join(exp_dir, "simulation.log"))
            copied_files["simulation.log"] = "simulation.log"

        # Determine authentic simulation timestamp from run_config or current time
        sim_ts = datetime.now().isoformat(timespec="seconds")
        rc_path = os.path.join(exp_dir, "run_config.json")
        if os.path.isfile(rc_path):
            try:
                with open(rc_path, "r", encoding="utf-8") as frc:
                    rc_ts = json.load(frc).get("timestamp")
                    if rc_ts:
                        sim_ts = str(rc_ts)[:19]
            except Exception:
                pass

        failure_cfg = topology_dict.get("failure_config", {}) or {}
        manifest = {
            "serial_number": serial_number,
            "serial_label": serial_label,
            "simulation_id": exp_dirname,
            "source_run_id": base_run_name,
            "sim_timestamp": sim_ts,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "status": normalize_simulation_status(sim_result),
            "topology_name": topology_dict.get("name", "Custom Topology"),
            "node_count": len(nodes),
            "link_count": len(topology_dict.get("links", [])),
            "source_id": int(source_id) if source_id is not None else None,
            "sink_id": int(sink_id) if sink_id is not None else None,
            "packet_count": cfg.get("packet_count") or metrics.get("source_tx", {}).get("value"),
            "packet_interval": cfg.get("packet_interval"),
            "sim_duration": cfg.get("sim_duration", 60.0),
            "wall_duration_seconds": sim_result.get("duration_seconds"),
            "learning_mode": learning_mode,
            "self_healing_mode": self_healing_mode,
            "pretrained_qtable_identity": pretrained_identity,
            "initial_route_mode": cfg.get("initial_route_mode", "auto"),
            "requested_initial_route": cfg.get("requested_initial_route"),
            "failure_config": failure_cfg,
            "config": cfg,
            "topology_dict": topology_dict,
            "container_map": cmap_str,
            "participating_nodes": participating_nodes,
            "initial_q_table": _normalize_q_table_dict(initial_q_table),
            "final_q_table": _normalize_q_table_dict(dumped_q_table),
            "dumped_q_table_node_id": dumped_node_id,
            "node_qtables": node_qtables,
            "metrics": metrics,
            "observed_routes": observed_routes,
            "node_energy": {str(k): v for k, v in node_energy.items()},
            "rl_events": rl_events,
            "q_updates": q_updates,
            "cand_q_updates": cand_q_updates,
            "events": events,
            "state_visits": {str(k): v for k, v in state_visits.items()},
            "run_info": parsed.get("run_info", {}),
            "copied_files": copied_files,
        }

        manifest_path = os.path.join(exp_dir, _MANIFEST_FILENAME)
        tmp_manifest = manifest_path + ".tmp"
        with open(tmp_manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        os.replace(tmp_manifest, manifest_path)

    manifest["experiment_dir"] = exp_dir
    return True, f"Saved as {serial_label} ({exp_dirname}).", manifest


def list_saved_simulations(store_dir: str = DEFAULT_SAVED_SIMS_DIR) -> List[Dict[str, Any]]:
    """
    Loads all permanently saved simulations from disk ordered by serial number
    (Simulation #001, #002, #003, ...). Never returns sample or dummy entries.
    """
    if not os.path.isdir(store_dir):
        return []

    records: List[Dict[str, Any]] = []
    for entry in os.listdir(store_dir):
        exp_dir = os.path.join(store_dir, entry)
        manifest_path = os.path.join(exp_dir, _MANIFEST_FILENAME)
        if not os.path.isdir(exp_dir) or not os.path.isfile(manifest_path):
            continue
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["experiment_dir"] = exp_dir
            records.append(data)
        except Exception:
            continue

    records.sort(key=lambda r: (int(r.get("serial_number", 0)), str(r.get("saved_at", ""))))
    return records


def load_saved_simulation(
    simulation_id_or_serial: Any,
    store_dir: str = DEFAULT_SAVED_SIMS_DIR
) -> Optional[Dict[str, Any]]:
    """Loads a specific saved experiment completely from its immutable folder."""
    all_recs = list_saved_simulations(store_dir=store_dir)
    target = str(simulation_id_or_serial)
    for rec in all_recs:
        if str(rec.get("simulation_id")) == target or str(rec.get("serial_number")) == target:
            return rec
    return None


def reconstruct_saved_topology(record: Dict[str, Any]) -> Optional[NetworkGraph]:
    """Reconstructs the exact NetworkGraph saved for a specific experiment."""
    topo_dict = record.get("topology_dict")
    if isinstance(topo_dict, dict) and topo_dict.get("nodes"):
        return NetworkGraph.from_dict(topo_dict)

    exp_dir = record.get("experiment_dir", "")
    if exp_dir:
        topo_used = os.path.join(exp_dir, "topology_used.json")
        if os.path.isfile(topo_used):
            try:
                with open(topo_used, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                g = NetworkGraph(name=record.get("topology_name", "Saved Topology"))
                from models.uwsn_graph import Node
                for n in raw.get("nodes", []):
                    g.add_node(Node(
                        node_id=int(n["id"]),
                        name=f"Node {n['id']}",
                        role=str(n.get("role", "sensor")),
                        x=float(n.get("x", 100.0)),
                        y=float(n.get("y", 100.0)),
                        depth=float(n.get("depth", 50.0)),
                        energy=float(n.get("initial_energy", 100.0)),
                        max_energy=float(n.get("initial_energy", 100.0)),
                        tx_range=float(n.get("tx_range", 250.0)),
                    ))
                for lk in raw.get("links", []):
                    g.add_link(int(lk["u"]), int(lk["v"]))
                return g
            except Exception:
                pass
    return None


def _build_packet_hop_summaries(
    events: List[Dict[str, Any]],
    sink_rx_map: Dict[int, float]
) -> List[Dict[str, Any]]:
    """Builds chronological per-packet hop paths strictly from CANDIDATE_SELECT / SELF_HEAL_REROUTE events."""
    pkt_order: List[int] = []
    pkt_hops: Dict[int, List[int]] = {}
    pkt_times: Dict[int, List[float]] = {}
    pkt_modes: Dict[int, str] = {}

    for ev in events:
        etype = ev.get("event_type")
        p_uid = ev.get("packet_uid")
        t = float(ev.get("time", 0.0))
        if etype in ("CANDIDATE_SELECT", "SELF_HEAL_REROUTE") and p_uid is not None:
            nid = ev.get("node_id")
            nhop = ev.get("next_hop")
            if nid is None or nhop is None:
                continue
            p_int = int(p_uid)
            if p_int not in pkt_hops:
                pkt_hops[p_int] = [int(nid), int(nhop)]
                pkt_times[p_int] = [t]
                pkt_modes[p_int] = "RECOVERY" if etype == "SELF_HEAL_REROUTE" else str(ev.get("mode", "NORMAL"))
                pkt_order.append(p_int)
            else:
                if int(nhop) not in pkt_hops[p_int]:
                    pkt_hops[p_int].append(int(nhop))
                pkt_times[p_int].append(t)
                if etype == "SELF_HEAL_REROUTE" or ev.get("mode") == "RECOVERY":
                    pkt_modes[p_int] = "RECOVERY"

    rows = []
    for uid in pkt_order:
        hops = pkt_hops[uid]
        ts_list = pkt_times[uid]
        rows.append({
            "Packet ID": uid,
            "Start Time (s)": round(min(ts_list), 4),
            "Last Hop Time (s)": round(max(ts_list), 4),
            "Sink RX Time (s)": round(sink_rx_map[uid], 4) if uid in sink_rx_map else None,
            "Route Taken": " → ".join(f"Node {h}" for h in hops),
            "Mode": pkt_modes.get(uid, "NORMAL"),
            "hops": hops,
        })
    return rows


def analyze_experiment_routes(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Separates pre-failure initial route events and post-failure self-healing recovery
    events strictly from saved NS-3 trace events. Never fabricates routes or failures.
    """
    events = sorted(
        list(record.get("events", []) or []),
        key=lambda e: (float(e.get("time", 0.0)), int(e.get("packet_uid") or 0))
    )
    obs = record.get("observed_routes") or extract_observed_routes(events)
    metrics = record.get("metrics", {}) or {}
    failure_cfg = record.get("failure_config") or {}

    fault_inject_events = [e for e in events if e.get("event_type") == "FAULT_INJECT"]
    fault_detect_events = [e for e in events if e.get("event_type") == "FAULT_DETECT"]
    reroute_events = [e for e in events if e.get("event_type") == "SELF_HEAL_REROUTE"]
    sink_rx_map = {
        int(e["packet_uid"]): float(e["time"])
        for e in events
        if e.get("event_type") == "SINK_RX" and e.get("packet_uid") is not None
    }

    first_fault_time = float(fault_inject_events[0]["time"]) if fault_inject_events else None
    first_detect_time = float(fault_detect_events[0]["time"]) if fault_detect_events else None
    first_reroute_time = float(reroute_events[0]["time"]) if reroute_events else None

    failed_nodes_observed = sorted({
        int(e["node_id"]) for e in fault_inject_events if e.get("node_id") is not None
    } | {
        int(e["failed_neighbor"]) for e in fault_detect_events if e.get("failed_neighbor") is not None
    })
    failed_nodes_configured = sorted({int(x) for x in (failure_cfg.get("failed_nodes") or [])})
    failed_links_configured = list(failure_cfg.get("failed_links") or [])

    t_cut = first_fault_time if first_fault_time is not None else first_detect_time

    if t_cut is not None:
        pre_events = [e for e in events if float(e.get("time", 0.0)) < t_cut]
        post_events = [e for e in events if float(e.get("time", 0.0)) >= t_cut]
    else:
        pre_events = list(events)
        post_events = []

    # Recompute observed routes strictly from events if needed
    initial_obs_route = list(obs.get("initial_observed_route") or [])
    alternate_obs_route = list(obs.get("alternate_observed_route") or [])

    pre_packets = _build_packet_hop_summaries(pre_events, sink_rx_map)
    post_packets = _build_packet_hop_summaries(post_events, sink_rx_map)

    if not initial_obs_route and pre_packets:
        initial_obs_route = list(pre_packets[0]["hops"])
    if not alternate_obs_route and post_packets:
        for pp in post_packets:
            if pp["hops"] != initial_obs_route or pp["Mode"] == "RECOVERY":
                alternate_obs_route = list(pp["hops"])
                break

    rec_dur = metrics.get("recovery_time", {}).get("value") if isinstance(metrics.get("recovery_time"), dict) else metrics.get("recovery_time_s")
    reroute_elapsed = None
    if first_fault_time is not None and first_reroute_time is not None and first_reroute_time >= first_fault_time:
        reroute_elapsed = round(first_reroute_time - first_fault_time, 3)

    return {
        "requested_route_mode": record.get("initial_route_mode", "auto"),
        "requested_initial_route": record.get("requested_initial_route"),
        "initial_observed_route": initial_obs_route,
        "alternate_observed_route": alternate_obs_route,
        "all_events": events,
        "pre_failure_events": pre_events,
        "post_failure_events": post_events,
        "pre_failure_packets": pre_packets,
        "post_failure_packets": post_packets,
        "fault_inject_events": fault_inject_events,
        "fault_detect_events": fault_detect_events,
        "reroute_events": reroute_events,
        "first_fault_time": first_fault_time,
        "first_detect_time": first_detect_time,
        "first_reroute_time": first_reroute_time,
        "reroute_elapsed_s": reroute_elapsed,
        "recovery_duration_s": rec_dur,
        "failed_nodes_observed": failed_nodes_observed,
        "failed_nodes_configured": failed_nodes_configured,
        "failed_links_configured": failed_links_configured,
        "has_failure_activity": bool(
            fault_inject_events or fault_detect_events or reroute_events or failed_nodes_configured or failed_links_configured
        ),
    }


def compute_experiment_throughput(
    events: List[Dict[str, Any]],
    sim_duration: Optional[float] = None
) -> Dict[str, Any]:
    """
    Calculates authentic sink throughput strictly from logged SINK_RX bytes & timestamps.
    Explicitly returns None/Unavailable when delivery byte logs are absent.
    """
    rx_evs = [e for e in events if e.get("event_type") == "SINK_RX" and e.get("size_bytes") is not None]
    tx_evs = [e for e in events if e.get("event_type") == "SOURCE_TX"]

    if not rx_evs:
        return {
            "bps": None,
            "pps": None,
            "total_bytes": 0,
            "provenance": METRIC_UNAVAILABLE,
            "notes": "No SINK_RX byte/timestamp records available.",
        }

    total_bytes = sum(int(e["size_bytes"]) for e in rx_evs)
    rx_times = [float(e["time"]) for e in rx_evs]
    tx_times = [float(e["time"]) for e in tx_evs]
    t_start = min(tx_times) if tx_times else min(rx_times)
    t_end = max(rx_times)
    window = t_end - t_start
    if window <= 0.0 and sim_duration and float(sim_duration) > 0.0:
        window = float(sim_duration)

    if window <= 0.0:
        return {
            "bps": None,
            "pps": None,
            "total_bytes": total_bytes,
            "provenance": METRIC_UNAVAILABLE,
            "notes": "Insufficient transmission time span to compute throughput.",
        }

    bps = round((total_bytes * 8.0) / window, 2)
    pps = round(len(rx_evs) / window, 4)
    return {
        "bps": bps,
        "pps": pps,
        "total_bytes": total_bytes,
        "window_s": round(window, 3),
        "provenance": METRIC_CALCULATED,
        "notes": f"{total_bytes} bytes delivered over {window:.2f}s active window",
    }


def build_chronological_event_log(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Builds a unified chronological event list combining trace events with
    [Q-TABLE-UPDATE] and [CAND-Q-UPDATE] records, mapping container indices
    to actual topology node IDs.
    """
    raw_cmap = record.get("container_map") or {}
    cmap = {int(k): int(v) for k, v in raw_cmap.items()}
    topo = record.get("topology_dict") or {}
    known_ids = {int(n["id"]) for n in topo.get("nodes", []) if n.get("id") is not None}

    rows: List[Dict[str, Any]] = []
    for ev in (record.get("events") or []):
        etype = str(ev.get("event_type", "EVENT"))
        disp_type = "ACK" if etype == "ACK_RECV" else etype
        nid = ev.get("node_id")
        rows.append({
            "Time (s)": float(ev.get("time", 0.0)),
            "Event Type": disp_type,
            "Node ID": f"Node {int(nid)}" if nid is not None else "-",
            "Packet ID": f"#{int(ev['packet_uid'])}" if ev.get("packet_uid") is not None else "-",
            "Details": str(ev.get("details") or disp_type),
        })

    for q in (record.get("q_updates") or []):
        rnid = resolve_node_identifier(q.get("node_id"), cmap, known_ids)
        act_id = int(q.get("action", 0))
        act_name = ACTION_NAMES.get(act_id, _ACTION_LABELS.get(act_id, str(act_id)))
        rows.append({
            "Time (s)": float(q.get("time", 0.0)),
            "Event Type": "Q-TABLE-UPDATE",
            "Node ID": f"Node {rnid}" if rnid is not None else "-",
            "Packet ID": "-",
            "Details": (
                f"S{q.get('state', 0)} / {act_name}: "
                f"OldQ={float(q.get('old_q', 0.0)):.4f} -> NewQ={float(q.get('new_q', 0.0)):.4f} "
                f"(Reward={float(q.get('reward', 0.0)):+.4f}, Delta={float(q.get('delta_q', 0.0)):+.4f})"
            ),
        })

    for cq in (record.get("cand_q_updates") or []):
        nid = cq.get("node_id")
        rows.append({
            "Time (s)": float(cq.get("time", 0.0)),
            "Event Type": "CAND-Q-UPDATE",
            "Node ID": f"Node {int(nid)}" if nid is not None else "-",
            "Packet ID": "-",
            "Details": (
                f"Neighbor Node {cq.get('neighbor_id')} (CandState={cq.get('cand_state')}): "
                f"OldQ={float(cq.get('old_q', 0.0)):.4f} -> NewQ={float(cq.get('new_q', 0.0)):.4f} "
                f"(Reward={float(cq.get('reward', 0.0)):+.4f})"
            ),
        })

    rows.sort(key=lambda r: (r["Time (s)"], str(r["Event Type"])))
    return rows

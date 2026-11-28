"""
simulation.py - Section 3: Self-Healing NS-3 Simulation, Live Telemetry & Node-Wise Q-Table View.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet v2 NS-3 Simulation Interface

Connects the user-designed topology from Build Network directly to the verified NS-3 C++ execution engine
via the NS-3 Topology Exporter, NS-3 Runner, and NS-3 Output Parser.
Strict Theme Requirement: NO BLUE. Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import os
import re
import json
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from typing import Dict, Any, Optional, List, Tuple

from theme import (
    COLOR_DEEP_FOREST,
    COLOR_DARK_MOSS,
    COLOR_MUTED_GREEN,
    COLOR_LIME_ACCENT,
    COLOR_WARM_SAND,
    COLOR_OFF_WHITE,
    COLOR_MUTED_TEXT,
    COLOR_FAILURE_RED,
    render_header,
    render_alert,
    set_active_section
)
from models.uwsn_graph import NetworkGraph, get_template_topology
from components.sim_player import render_sim_player_html

# NS-3 Integration Components
from utils.ns3_topology_export import validate_graph_for_ns3
from utils.ns3_runner import (
    run_ns3_simulation,
    start_ns3_simulation_async,
    cancel_simulation,
    is_simulation_running,
    get_active_run_context,
    compute_sufficient_sim_duration,
    DEFAULT_NS3_EXECUTABLE,
    STATUS_COMPLETED,
    STATUS_CANCELLED,
    SimulationRunContext
)
from utils.ns3_results_parser import (
    NS3LogParser,
    parse_and_save_run_artifacts,
    reconstruct_q_table_from_updates,
    extract_observed_routes,
    METRIC_CALCULATED
)
from utils.rl_state_decoder import decode_16_state, decode_action
from utils.experiment_store import save_confirmed_simulation, DEFAULT_SAVED_SIMS_DIR


# Path to authentic pretrained Q-table
_VIEW_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_VIEW_DIR)
_PROJECT_ROOT = os.path.dirname(_APP_DIR)
DEFAULT_PRETRAINED_QTABLE_PATH = os.path.join(
    _PROJECT_ROOT,
    "results_p10_recovery",
    "dashboard_runs",
    "_validation_topologies",
    "p10_4_5_trained_qtable.txt"
)

ACTION_COLS_MAP = {0: "FORWARD", 1: "DEFER", 2: "AVOID"}
_SHORT_TO_FULL_ACTION = {"FWD": "FORWARD", "DEF": "DEFER", "AVD": "AVOID"}


def load_pretrained_q_table_dict(filepath: str) -> Dict[int, Dict[str, float]]:
    """Loads authentic 16x3 Q-table values from pretrained file into structured dict."""
    table = {s: {"FWD": 0.0, "DEF": 0.0, "AVD": 0.0} for s in range(16)}
    act_map = {0: "FWD", 1: "DEF", 2: "AVD"}
    if not filepath or not os.path.isfile(filepath):
        return table
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 4 and parts[0] == "Q":
                    s = int(parts[1])
                    a = int(parts[2])
                    val = float(parts[3])
                    if s in table and a in act_map:
                        table[s][act_map[a]] = val
    except Exception:
        pass
    return table


def build_container_index_to_node_id_map(
    graph: Optional[NetworkGraph] = None,
    output_dir: Optional[str] = None
) -> Dict[int, int]:
    """
    Builds a deterministic mapping from NS-3 NodeContainer index (0, 1, 2...)
    to actual network node IDs (e.g. 100, 101, 199).

    Resolution Order:
    1. topology_used.json in the run output directory (exact recorded simulation topology).
    2. Deterministic NS-3 container index assignment from the current graph:
       - Index 0: Source node
       - Index 1 to N-2: Intermediate sensor/relay nodes sorted ascending by ID
       - Index N-1: Sink node
    """
    mapping: Dict[int, int] = {}

    if output_dir and os.path.isdir(output_dir):
        topo_path = os.path.join(output_dir, "topology_used.json")
        if os.path.isfile(topo_path):
            try:
                with open(topo_path, "r", encoding="utf-8") as f:
                    topo_data = json.load(f)
                nodes_list = topo_data.get("nodes", [])
                for nd in nodes_list:
                    c_idx = nd.get("container_index")
                    n_id = nd.get("id")
                    if c_idx is not None and n_id is not None:
                        mapping[int(c_idx)] = int(n_id)
                if mapping:
                    return mapping
            except Exception:
                pass

    if graph and hasattr(graph, "nodes") and graph.nodes:
        sources = [n for n in graph.nodes.values() if n.role == "source"]
        sinks = [n for n in graph.nodes.values() if n.role == "sink"]
        if len(sources) >= 1 and len(sinks) >= 1:
            src = sources[0]
            snk = sinks[0]
            relays = [
                n for n in graph.nodes.values()
                if n.id != src.id and n.id != snk.id
            ]
            relays.sort(key=lambda n: n.id)
            ordered = [src] + relays + [snk]
            for idx, n in enumerate(ordered):
                mapping[idx] = n.id

    return mapping


def format_reward_ledger_node(
    raw_node_val: Any,
    container_map: Dict[int, int],
    graph: Optional[NetworkGraph] = None
) -> str:
    """
    Formats the node identifier for display in RL telemetry.
    - If mapped to a sensor ID: displays e.g. 'Node 100', 'Node 101', 'Node 102'.
    - If raw index cannot be mapped: displays 'Container Index {idx} (Unmapped)'.
    Never guesses or fabricates missing mappings.
    """
    if raw_node_val is None or str(raw_node_val).strip() == "" or str(raw_node_val) == "-":
        return "-"

    try:
        raw_int = int(raw_node_val)
    except (ValueError, TypeError):
        return f"Unknown ({raw_node_val})"

    if raw_int in container_map:
        mapped_id = container_map[raw_int]
        return f"Node {mapped_id}"

    if graph and hasattr(graph, "nodes") and raw_int in graph.nodes:
        return f"Node {raw_int}"

    return f"Container Index {raw_int} (Unmapped)"


def resolve_q_update_node_id(
    raw_node_val: Any,
    container_map: Dict[int, int],
    graph: Optional[NetworkGraph] = None
) -> Optional[int]:
    """
    Resolves a raw node identifier from NS-3 [Q-TABLE-UPDATE] or [ENV-REWARD] logs
    to its actual network node ID using container_map (e.g., 0 -> 100, 1 -> 101)
    or direct topology node match. Returns None only when unparseable.
    """
    if raw_node_val is None:
        return None
    try:
        raw_int = int(raw_node_val)
    except (ValueError, TypeError):
        return None

    if raw_int in container_map:
        return int(container_map[raw_int])
    if graph and hasattr(graph, "nodes") and raw_int in graph.nodes:
        return int(raw_int)
    return raw_int


def get_participating_q_nodes(
    graph: Optional[NetworkGraph],
    container_map: Dict[int, int],
    q_updates: Optional[List[Dict[str, Any]]] = None,
    events: Optional[List[Dict[str, Any]]] = None
) -> List[int]:
    """
    Dynamically gathers all participating forwarding sensor/relay/source node IDs
    from the actual topology and NS-3 learning/routing records. Never hardcodes IDs.
    """
    node_ids = set()

    # 1. All non-sink nodes from current NetworkGraph
    if graph and hasattr(graph, "nodes") and graph.nodes:
        for nid, node in graph.nodes.items():
            if node.role != "sink":
                node_ids.add(int(nid))

    # 2. All mapped non-sink node IDs from container_map (topology_used.json)
    sink_ids = {n.id for n in graph.get_sink_nodes()} if (graph and hasattr(graph, "get_sink_nodes")) else set()
    for mapped_nid in container_map.values():
        if int(mapped_nid) not in sink_ids:
            node_ids.add(int(mapped_nid))

    # 3. Any node IDs that actually produced Q-updates or forwarding candidate selections
    for u in (q_updates or []):
        rnid = resolve_q_update_node_id(u.get("node_id"), container_map, graph)
        if rnid is not None and rnid not in sink_ids:
            node_ids.add(int(rnid))

    for ev in (events or []):
        if ev.get("event_type") in ("CANDIDATE_SELECT", "SELF_HEAL_REROUTE") and ev.get("node_id") is not None:
            nid = int(ev["node_id"])
            if nid not in sink_ids:
                node_ids.add(nid)

    return sorted(node_ids)


def build_node_q_table_and_latest_update(
    target_node_id: int,
    q_updates: Optional[List[Dict[str, Any]]],
    container_map: Dict[int, int],
    graph: Optional[NetworkGraph] = None,
    init_table: Optional[Dict[int, Dict[str, float]]] = None,
    dumped_q_table: Optional[Dict[Any, Dict[str, float]]] = None,
    dumped_node_id: Optional[int] = None
) -> Tuple[Dict[int, Dict[str, float]], Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Reconstructs the individual 16x3 Q-table strictly for target_node_id from genuine
    NS-3 [Q-TABLE-UPDATE] events. Never merges or borrows updates from other nodes.

    Returns:
        (q_matrix_16x3, latest_update_for_node, all_updates_for_node)
    """
    target_id = int(target_node_id)
    node_updates: List[Dict[str, Any]] = []

    for u in (q_updates or []):
        resolved_nid = resolve_q_update_node_id(u.get("node_id"), container_map, graph)
        if resolved_nid == target_id:
            entry = dict(u)
            entry["resolved_node_id"] = resolved_nid
            node_updates.append(entry)

    node_updates.sort(key=lambda u: (u.get("time", 0.0), u.get("total_updates", 0)))

    if node_updates:
        # Filter already applied cleanly above; pass node_id=None to avoid re-filtering resolved vs container index
        q_matrix = reconstruct_q_table_from_updates(node_updates, initial_table=init_table, node_id=None)
        latest_up = node_updates[-1]
        return q_matrix, latest_up, node_updates

    # If no runtime updates occurred for this node (e.g. frozen mode or non-traversed relay),
    # check if final NS-3 diagnostic dump belongs specifically to this node; otherwise use initial table.
    if dumped_q_table and dumped_node_id is not None and int(dumped_node_id) == target_id:
        norm_dump: Dict[int, Dict[str, float]] = {}
        for s in range(16):
            row = dumped_q_table.get(s) or dumped_q_table.get(str(s)) or {"FWD": 0.0, "DEF": 0.0, "AVD": 0.0}
            norm_dump[s] = {
                "FWD": float(row.get("FWD", 0.0)),
                "DEF": float(row.get("DEF", 0.0)),
                "AVD": float(row.get("AVD", 0.0))
            }
        return norm_dump, None, []

    base_matrix = reconstruct_q_table_from_updates([], initial_table=init_table, node_id=None)
    return base_matrix, None, []


def build_reference_state_table_rows() -> List[Dict[str, Any]]:
    """
    Builds the static 16-state structural reference table using the exact project formula:
    state = (faultLevel * 8) + (energyLevel * 2) + progressLevel
    """
    rows = []
    for s_id in range(16):
        dec = decode_16_state(s_id)
        rows.append({
            "State": s_id,
            "Fault Level": f"{dec['fault_level']} ({'Suspect' if dec['fault_level'] == 1 else 'Healthy'})",
            "Energy Level": f"{dec['energy_level']} ({dec['energy_label']})",
            "Progress Level": f"{dec['progress_level']} ({dec['progress_label']})"
        })
    return rows


def extract_qtable_node_id(
    log_path: Optional[str] = None,
    parsed_data: Optional[Dict[str, Any]] = None
) -> str:
    """
    Extracts the node ID for which the Q-table diagnostics were emitted in NS-3.
    Matches '=== RL Diagnostics Node (\\d+) ==='.
    """
    candidate_paths = []
    if log_path:
        candidate_paths.append(log_path)
    if parsed_data and isinstance(parsed_data, dict):
        src = parsed_data.get("run_info", {}).get("source_log") or parsed_data.get("run_info", {}).get("log_source")
        if src and src not in candidate_paths:
            candidate_paths.append(src)

    for p in candidate_paths:
        if p and os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if "=== RL Diagnostics Node" in line:
                            m = re.search(r"===\s*RL Diagnostics Node\s+(\d+)\s*===", line)
                            if m:
                                return m.group(1)
            except Exception:
                pass

    return "101"


def execute_ns3_run(graph: NetworkGraph, config: Dict[str, Any]) -> bool:
    """
    Executes real NS-3 simulation in WSL with the current topology and configuration.
    Parses and stores results in session state without modifying original datasets.
    """
    if is_simulation_running():
        st.session_state.sim_alert = (
            "warning",
            "<strong>Simulation Busy:</strong> Another NS-3 simulation process is currently running. Please wait for it to finish."
        )
        return False

    is_ns3_valid, ns3_errors, _ = validate_graph_for_ns3(graph, active_source_id=config.get("source_node_id"))
    if not is_ns3_valid:
        error_items = " &bull; ".join(ns3_errors)
        st.session_state.sim_alert = (
            "error",
            f"<strong>Cannot Execute NS-3 Simulation:</strong> {error_items}. "
            "Please configure a valid Source (Index 0), Sink, and at least one connected path in <strong>Build Network</strong>."
        )
        return False

    clean_label = graph.name.lower().replace(" ", "_").replace("-", "_")[:25]
    res = run_ns3_simulation(
        topology=graph,
        config=config,
        run_label=f"web_{clean_label}"
    )

    st.session_state.last_sim_result = res
    st.session_state.last_run_config = config
    st.session_state.last_sim_graph_name = graph.name

    if res.get("success"):
        output_dir = res.get("output_dir", "")
        parse_ok, parse_msg, parsed_data = parse_and_save_run_artifacts(output_dir)

        if parse_ok:
            st.session_state.last_parsed_data = parsed_data
            duration = res.get("duration_seconds", 0.0)
            st.session_state.sim_alert = (
                "success",
                f"<strong>NS-3 Simulation Succeeded!</strong> Executed in {duration:.2f}s. "
                f"Artifacts preserved in <code>{output_dir}</code>."
            )
            return True
        else:
            st.session_state.last_parsed_data = None
            st.session_state.sim_alert = (
                "warning",
                f"NS-3 simulation finished with exit code 0, but log parsing returned a warning: {parse_msg}"
            )
            return False
    else:
        st.session_state.last_parsed_data = None
        status = res.get("status", "EXECUTION_ERROR")
        msg = res.get("message", "Simulation failed to execute.")
        st.session_state.sim_alert = (
            "error",
            f"<strong>NS-3 Execution Failed [{status}]:</strong> {msg}"
        )
        return False


def _render_node_wise_q_table_and_latest_update(
    graph: NetworkGraph,
    container_map: Dict[int, int],
    q_updates: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    config: Dict[str, Any],
    dumped_q_table: Optional[Dict[Any, Dict[str, float]]] = None,
    dumped_node_id: Optional[int] = None,
    widget_key_suffix: str = "main"
):
    """
    Renders Section 2 (Live Q-table — Node-wise View) and Section 3 (Latest Q-value Update)
    using strictly real NS-3 Q-table update records separated per sensor ID.
    """
    st.subheader("2. Live Q-table — Node-wise View")

    participating_nodes = get_participating_q_nodes(
        graph=graph,
        container_map=container_map,
        q_updates=q_updates,
        events=events
    )

    if not participating_nodes:
        st.info("No participating sensors available in the current topology.")
        st.subheader("3. Latest Q-value Update")
        st.caption("No Q-value update recorded.")
        return

    # Dynamic sensor selector (populated solely from topology + learning records)
    def _fmt_node(nid: int) -> str:
        node_obj = graph.nodes.get(nid) if (graph and hasattr(graph, "nodes")) else None
        if node_obj:
            up_cnt = sum(1 for u in q_updates if resolve_q_update_node_id(u.get("node_id"), container_map, graph) == nid)
            role_lbl = node_obj.role.capitalize()
            return f"Node {nid} ({role_lbl}) — {up_cnt} updates" if q_updates else f"Node {nid} ({role_lbl})"
        return f"Node {nid}"

    sel_col1, sel_col2 = st.columns([2.0, 2.5])
    with sel_col1:
        prev_sel = st.session_state.get("qtable_selected_node_id")
        default_idx = participating_nodes.index(prev_sel) if prev_sel in participating_nodes else 0
        selected_q_node = st.selectbox(
            "Select Sensor Node",
            options=participating_nodes,
            index=default_idx,
            format_func=_fmt_node,
            key=f"qtable_node_selector_{widget_key_suffix}"
        )
        st.session_state["qtable_selected_node_id"] = selected_q_node

    init_table = None
    if config.get("load_qtable_path"):
        init_table = load_pretrained_q_table_dict(config.get("load_qtable_path"))

    q_matrix, latest_up, node_updates = build_node_q_table_and_latest_update(
        target_node_id=selected_q_node,
        q_updates=q_updates,
        container_map=container_map,
        graph=graph,
        init_table=init_table,
        dumped_q_table=dumped_q_table,
        dumped_node_id=dumped_node_id
    )

    with sel_col2:
        mode_note = "Pretrained Initial Policy" if config.get("load_qtable_path") else "Zero-Initialized Online Policy"
        st.markdown(
            f"<div style='padding-top:28px; font-size:0.84rem; color:{COLOR_MUTED_TEXT};'>"
            f"Individual Q-table for <strong style='color:{COLOR_LIME_ACCENT};'>Node {selected_q_node}</strong> &bull; "
            f"Base: <strong style='color:{COLOR_OFF_WHITE};'>{mode_note}</strong> &bull; "
            f"Updates: <strong style='color:{COLOR_LIME_ACCENT};'>{len(node_updates)}</strong>"
            f"</div>",
            unsafe_allow_html=True
        )

    # Identify exact cell to highlight for this specific node
    hl_state = latest_up.get("state") if latest_up else None
    hl_action_col = ACTION_COLS_MAP.get(latest_up.get("action")) if latest_up else None

    rows = []
    for s_id in range(16):
        r = q_matrix.get(s_id, {"FWD": 0.0, "DEF": 0.0, "AVD": 0.0})
        rows.append({
            "State": s_id,
            "FORWARD": round(float(r.get("FWD", 0.0)), 4),
            "DEFER": round(float(r.get("DEF", 0.0)), 4),
            "AVOID": round(float(r.get("AVD", 0.0)), 4)
        })

    df_q = pd.DataFrame(rows)

    def _highlight_cell(row):
        styles = [""] * len(row)
        if hl_state is not None and int(row["State"]) == int(hl_state) and hl_action_col in row.index:
            col_idx = list(row.index).index(hl_action_col)
            styles[col_idx] = "background-color: #3E5E3C; color: #C5D86D; font-weight: 800; border: 2px solid #C5D86D;"
        return styles

    styled_df = df_q.style.apply(_highlight_cell, axis=1).format({
        "FORWARD": "{:.4f}",
        "DEFER": "{:.4f}",
        "AVOID": "{:.4f}"
    })
    st.dataframe(styled_df, use_container_width=True, hide_index=True, height=598)

    # Section 3: Latest Q-value Update for this selected node
    st.subheader("3. Latest Q-value Update")
    if latest_up is not None:
        act_name = ACTION_COLS_MAP.get(latest_up.get("action", 0), "FORWARD")
        u_cols = st.columns(7)
        with u_cols[0]:
            st.metric("Node ID", f"Node {selected_q_node}")
        with u_cols[1]:
            st.metric("State", f"S{latest_up.get('state', 0)}")
        with u_cols[2]:
            st.metric("Action", act_name)
        with u_cols[3]:
            st.metric("Old Q-value", f"{latest_up.get('old_q', 0.0):.4f}")
        with u_cols[4]:
            st.metric("Reward", f"{latest_up.get('reward', 0.0):+.4f}")
        with u_cols[5]:
            st.metric("New Q-value", f"{latest_up.get('new_q', 0.0):.4f}")
        with u_cols[6]:
            st.metric("Delta Q", f"{latest_up.get('delta_q', 0.0):+.4f}")

        with st.expander(f"Chronological Updates for Node {selected_q_node} ({len(node_updates)})", expanded=False):
            hist_rows = []
            for u in reversed(node_updates):
                hist_rows.append({
                    "Time (s)": f"{u.get('time', 0.0):.3f}",
                    "Node ID": f"Node {selected_q_node}",
                    "State": u.get("state", 0),
                    "Action": ACTION_COLS_MAP.get(u.get("action", 0), "FORWARD"),
                    "Old Q-value": f"{u.get('old_q', 0.0):.4f}",
                    "Reward": f"{u.get('reward', 0.0):+.4f}",
                    "New Q-value": f"{u.get('new_q', 0.0):.4f}",
                    "Delta Q": f"{u.get('delta_q', 0.0):+.4f}"
                })
            st.dataframe(pd.DataFrame(hist_rows), use_container_width=True, hide_index=True)
    else:
        st.info(
            f"No `[Q-TABLE-UPDATE]` events recorded for **Node {selected_q_node}**"
            + (" (Frozen evaluation keeps Q-values fixed)." if not config.get("continuous_learning", False) else " in this run.")
        )


def _render_reference_state_table():
    """Renders Section 4: Permanent 16-state structural Reference State Table."""
    st.subheader("4. Reference State Table")
    st.caption(
        "Static structural mapping formula: `state = (faultLevel × 8) + (energyLevel × 2) + progressLevel` (not live simulation output)."
    )
    ref_df = pd.DataFrame(build_reference_state_table_rows())
    st.dataframe(ref_df, use_container_width=True, hide_index=True, height=598)


def _render_live_network_section(
    graph: NetworkGraph,
    routing_info: Dict[str, Any],
    events: List[Dict[str, Any]],
    metrics: Dict[str, Any],
    node_energy: Dict[int, Dict[str, Any]],
    config: Dict[str, Any],
    sim_duration: float,
    is_running: bool = False,
    elapsed: float = 0.0,
    pid: Optional[int] = None,
    lines_written: int = 0,
    run_id: Optional[str] = None
):
    """
    Renders Section 1: Live Network Simulation (canvas, actual routes, failures, real telemetry & event trace).
    Gives the interactive network visualization the primary display space.
    """
    st.subheader("1. Live Network Simulation")

    if is_running:
        c_status, c_btn = st.columns([4.2, 1.2])
        with c_status:
            st.markdown(
                f"""
                <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid {COLOR_LIME_ACCENT}; border-radius:8px; padding:10px 14px; font-size:0.84rem;">
                    <strong style="color:{COLOR_WARM_SAND};">NS-3 SIMULATION RUNNING</strong> &bull;
                    Elapsed: <strong style="color:{COLOR_LIME_ACCENT};">{elapsed:.1f}s</strong> &bull;
                    Log Lines: <strong style="color:{COLOR_OFF_WHITE};">{lines_written}</strong> &bull;
                    PID: <code>{pid or 'active'}</code>
                </div>
                """,
                unsafe_allow_html=True
            )
        with c_btn:
            if st.button("⏹ Stop Simulation", type="secondary", use_container_width=True, key="btn_cancel_sim"):
                cancel_simulation(run_id)
                st.session_state.sim_alert = ("warning", "Simulation process cancelled by user.")
                st.rerun()

    # Main interactive simulation canvas (prominent height)
    sim_html = render_sim_player_html(
        graph.to_dict(),
        routing_info,
        events=events,
        sim_duration=float(sim_duration),
        auto_play=False,
        canvas_height=650
    )
    components.html(sim_html, height=655, scrolling=False)

    # Real Simulation Metrics & Route Telemetry (only when real run data exists)
    has_real_metrics = bool(metrics and (metrics.get("source_tx", {}).get("value", 0) > 0 or events))
    if has_real_metrics:
        src_tx = metrics.get("source_tx", {}).get("value", 0)
        snk_rx = metrics.get("sink_rx", {}).get("value", 0)
        pdr_val = metrics.get("pdr", {}).get("value", 0.0)
        loss_val = metrics.get("packet_loss", {}).get("value", max(0, src_tx - snk_rx))
        reroutes_val = metrics.get("route_changes", {}).get("value", 0)
        timeouts_val = metrics.get("ack_timeouts", {}).get("value", 0)
        lat_val = metrics.get("avg_latency", {}).get("value")
        rec_val = metrics.get("recovery_time", {}).get("value")
        energy_val = metrics.get("total_energy_consumed", {}).get("value")

        req_pkts = config.get("packet_count", "Auto")
        m_cols = st.columns(7)
        with m_cols[0]:
            st.metric("Configured", req_pkts)
        with m_cols[1]:
            st.metric("Transmitted (TX)", src_tx)
        with m_cols[2]:
            st.metric("Delivered (RX)", snk_rx)
        with m_cols[3]:
            st.metric("Packet Loss", loss_val)
        with m_cols[4]:
            st.metric("PDR", f"{pdr_val:.1f}%")
        with m_cols[5]:
            st.metric("Reroutes", reroutes_val)
        with m_cols[6]:
            st.metric("ACK Timeouts", timeouts_val)

        # Genuine route & failure strip
        obs_routes = extract_observed_routes(events)
        init_obs = obs_routes.get("initial_observed_route", [])
        curr_obs = obs_routes.get("current_observed_route", [])
        alt_obs = obs_routes.get("alternate_observed_route", [])
        reroute_decisions = obs_routes.get("reroute_decisions", [])

        req_route = config.get("requested_initial_route")
        req_str = (
            " -> ".join(f"Node {x}" for x in req_route)
            if (config.get("initial_route_mode") == "manual" and req_route)
            else "Automatic (NS-3 VBF)"
        )
        init_str = " -> ".join(f"Node {x}" for x in init_obs) if init_obs else "Awaiting NS-3 forwarding event"
        curr_str = " -> ".join(f"Node {x}" for x in curr_obs) if curr_obs else "-"
        alt_str = " -> ".join(f"Node {x}" for x in alt_obs) if alt_obs else "None"

        inj_fail = metrics.get("injected_failure", {})
        if inj_fail.get("node_id") is not None:
            fail_str = f"Node {inj_fail['node_id']} @ t = {inj_fail.get('time', 0.0):.1f}s"
        else:
            fail_str = "None"

        if reroute_decisions:
            rr = reroute_decisions[0]
            rr_str = f"Node {rr['node_id']} bypassed failed Node {rr['failed_neighbor']} -> Node {rr['new_next_hop']} @ t={rr['time']:.2f}s"
        else:
            rr_str = "None"

        lat_str = f"{lat_val:.3f}s" if lat_val is not None else "N/A"
        rec_str = f"{rec_val:.2f}s" if rec_val is not None else "N/A"
        eng_str = f"{energy_val:.2f}J" if energy_val is not None else "Pending"

        st.markdown(
            f"""
            <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; border-radius:8px; padding:10px 14px; margin-top:8px; font-size:0.82rem;">
                <div style="display:grid; grid-template-columns: 1fr 1fr; gap:6px 14px;">
                    <div><span style="color:{COLOR_MUTED_TEXT};">Requested Initial Route:</span> <code>{req_str}</code></div>
                    <div><span style="color:{COLOR_MUTED_TEXT};">Actual Initial Route (NS-3):</span> <code style="color:{COLOR_LIME_ACCENT};">{init_str}</code></div>
                    <div><span style="color:{COLOR_MUTED_TEXT};">Current Packet Route:</span> <code style="color:{COLOR_LIME_ACCENT};">{curr_str}</code></div>
                    <div><span style="color:{COLOR_MUTED_TEXT};">Recovery Route (Post-Failure):</span> <code style="color:{COLOR_WARM_SAND};">{alt_str}</code></div>
                    <div><span style="color:{COLOR_MUTED_TEXT};">Failed Node:</span> <strong style="color:{COLOR_FAILURE_RED if fail_str != 'None' else COLOR_OFF_WHITE};">{fail_str}</strong></div>
                    <div><span style="color:{COLOR_MUTED_TEXT};">Reroute Decision:</span> <strong style="color:{COLOR_WARM_SAND};">{rr_str}</strong></div>
                </div>
                <div style="margin-top:6px; font-size:0.76rem; color:{COLOR_MUTED_TEXT};">
                    Avg Latency: <strong style="color:{COLOR_OFF_WHITE};">{lat_str}</strong> &bull;
                    Recovery Time: <strong style="color:{COLOR_WARM_SAND};">{rec_str}</strong> &bull;
                    Total Energy: <strong style="color:{COLOR_OFF_WHITE};">{eng_str}</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        # Real Node Energy & Event Log expanders
        if node_energy:
            with st.expander("Remaining Energy of Nodes (NS-3 EnergyModel Report)", expanded=False):
                energy_rows = []
                for nid in sorted(node_energy.keys()):
                    ne = node_energy[nid]
                    init_j = ne.get("initial_joules", 100.0)
                    rem_j = ne.get("remaining_joules", 0.0)
                    con_j = ne.get("consumed_joules", 0.0)
                    energy_rows.append({
                        "Node ID": f"Node {nid}",
                        "Role": ne.get("role", "relay"),
                        "Initial (J)": f"{init_j:.2f}",
                        "Remaining (J)": f"{rem_j:.4f}",
                        "Consumed (J)": f"{con_j:.4f}"
                    })
                st.dataframe(pd.DataFrame(energy_rows), use_container_width=True, hide_index=True)

        if events:
            with st.expander(f"NS-3 Packet & Routing Event Trace ({len(events)} events)", expanded=False):
                ev_rows = []
                for ev in events:
                    ev_rows.append({
                        "Time (s)": f"{ev.get('time', 0.0):.3f}",
                        "Event": ev.get("event_type", ""),
                        "Node": str(ev.get("node_id") if ev.get("node_id") is not None else "-"),
                        "Packet UID": str(ev.get("packet_uid") if ev.get("packet_uid") is not None else "-"),
                        "Next Hop": str(ev.get("next_hop") if ev.get("next_hop") is not None else "-"),
                        "Details": ev.get("details", "")
                    })
                st.dataframe(pd.DataFrame(ev_rows), use_container_width=True, hide_index=True)
    else:
        st.caption("Click **Run NS-3 Simulation** above to execute the topology and stream real NS-3 events.")


def _finalize_sim_context(ctx: SimulationRunContext, log_text: Optional[str] = None) -> None:
    """Persists completed/cancelled/failed simulation artifacts into session state and clears active_sim_context."""
    if log_text is None:
        log_text = ""
        if ctx.log_path and os.path.isfile(ctx.log_path):
            try:
                with open(ctx.log_path, "r", encoding="utf-8", errors="replace") as f:
                    log_text = f.read()
            except Exception:
                pass

    status = ctx.status
    elapsed = ctx.elapsed_seconds
    parse_ok, _, parsed_data = parse_and_save_run_artifacts(ctx.output_dir)
    if not parse_ok:
        parser = NS3LogParser()
        parsed_data = (
            parser.parse(log_text, run_id=ctx.run_id)
            if (log_text and log_text.strip())
            else parser._empty_result(ctx.log_path, ctx.run_id)
        )

    sim_res = {
        "success": status == STATUS_COMPLETED,
        "status": "SUCCESS" if status == STATUS_COMPLETED else status,
        "message": "Simulation executed successfully." if status == STATUS_COMPLETED else (ctx.error_message or f"Simulation ended with status {status}"),
        "output_dir": ctx.output_dir,
        "log_path": ctx.log_path,
        "config_path": ctx.config_path,
        "command_path": ctx.command_path,
        "topology_path": ctx.topology_path,
        "command": ctx.command,
        "exit_code": ctx.exit_code,
        "duration_seconds": elapsed,
        "stdout": log_text
    }
    st.session_state.last_sim_result = sim_res
    st.session_state.last_parsed_data = parsed_data
    st.session_state.active_sim_context = None

    if status == STATUS_COMPLETED:
        st.session_state.sim_alert = (
            "success",
            f"<strong>NS-3 Simulation Succeeded!</strong> Executed in {elapsed:.2f}s. Artifacts preserved in <code>{ctx.output_dir}</code>."
        )
    elif status == STATUS_CANCELLED:
        st.session_state.sim_alert = (
            "warning",
            "<strong>Simulation Cancelled:</strong> The NS-3 simulation process was stopped by user."
        )
    else:
        st.session_state.sim_alert = (
            "error",
            f"<strong>NS-3 Execution Ended [{status}]:</strong> {ctx.error_message or 'Non-zero exit code'}"
        )


@st.fragment(run_every=0.8)
def render_live_simulation_monitor(ctx: SimulationRunContext, graph: NetworkGraph, config: Dict[str, Any]):
    """
    Live streaming monitor refreshing every 800ms while NS-3 executes.
    Renders the exact 4-section layout using real incremental NS-3 log lines.
    """
    is_alive = ctx.is_alive
    elapsed = ctx.elapsed_seconds

    log_text = ""
    if ctx.log_path and os.path.isfile(ctx.log_path):
        try:
            with open(ctx.log_path, "r", encoding="utf-8", errors="replace") as f:
                log_text = f.read()
        except Exception:
            pass

    parser = NS3LogParser()
    live_res = (
        parser.parse(log_text, run_id=ctx.run_id)
        if (log_text and log_text.strip())
        else parser._empty_result(ctx.log_path, ctx.run_id)
    )
    container_map = build_container_index_to_node_id_map(graph=graph, output_dir=ctx.output_dir)

    if not is_alive:
        _finalize_sim_context(ctx, log_text=log_text)
        st.rerun()

    live_events = live_res.get("events", [])
    q_updates = live_res.get("q_updates", [])
    metrics = live_res.get("metrics", {})
    node_energy = live_res.get("node_energy", {})
    routing_info = graph.compute_simulation_routing()
    sim_dur = float(config.get("sim_duration", 60.0))

    # 1. Live Network Simulation
    _render_live_network_section(
        graph=graph,
        routing_info=routing_info,
        events=live_events,
        metrics=metrics,
        node_energy=node_energy,
        config=config,
        sim_duration=sim_dur,
        is_running=True,
        elapsed=elapsed,
        pid=ctx.pid,
        lines_written=ctx.lines_written,
        run_id=ctx.run_id
    )

    st.markdown("---")
    # 2. Live Q-table — Node-wise View & 3. Latest Q-value Update
    _render_node_wise_q_table_and_latest_update(
        graph=graph,
        container_map=container_map,
        q_updates=q_updates,
        events=live_events,
        config=config,
        dumped_q_table=live_res.get("q_table"),
        dumped_node_id=None,
        widget_key_suffix="live"
    )

    st.markdown("---")
    # 4. Reference State Table
    _render_reference_state_table()


def render_simulation_view():
    """Renders Section 3: NS-3 Simulation Controls, Live Network Simulation, Node-Wise Live Q-Table & Reference Table."""

    render_header(
        "Underwater Network Simulation",
        "Execute the verified NS-3 acoustic simulation and inspect live routing and node-wise Q-table updates."
    )

    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")

    graph: NetworkGraph = st.session_state.network_graph
    is_valid, validation_issues = graph.validate_topology()
    routing_info = graph.compute_simulation_routing()

    if not is_valid:
        render_alert(
            f"<strong>Cannot run simulation:</strong> {' &bull; '.join(validation_issues)}. "
            "Please return to the <strong>Build Network</strong> tab to configure a valid Source and Sink.",
            alert_type="warning"
        )
        if st.button("<< Return to Network Builder", key="btn_return_builder_invalid"):
            set_active_section("Build Network")
            st.rerun()
        return

    # -----------------------------------------------------------------
    # Compact Simulation Configuration Panel (Traffic + Initial Route)
    # -----------------------------------------------------------------
    valid_sources = graph.get_valid_source_nodes() or graph.get_source_nodes()
    valid_source_ids = [n.id for n in valid_sources]
    all_sinks = graph.get_sink_nodes()
    sink_node_id = all_sinks[0].id if all_sinks else None

    active_ctx = st.session_state.get("active_sim_context")
    if active_ctx is None:
        global_ctx = get_active_run_context()
        if global_ctx is not None and global_ctx.is_alive:
            active_ctx = global_ctx
    is_active_running = bool(active_ctx and active_ctx.is_alive)
    if active_ctx is not None and not is_active_running:
        _finalize_sim_context(active_ctx)
        active_ctx = None
    has_results = bool(st.session_state.get("last_parsed_data"))

    with st.expander("Simulation & Traffic Configuration", expanded=(not has_results and not is_active_running)):
        # Traffic Configuration (Step 8.2.1 Part A)
        traf_c1, traf_c2, traf_c3 = st.columns([1.2, 1.2, 1.6])
        with traf_c1:
            packet_count = st.number_input(
                "Number of Packets",
                min_value=10,
                max_value=1000,
                value=int(st.session_state.get("cfg_packet_count", 100)),
                step=10,
                key="cfg_packet_count"
            )
        with traf_c2:
            interval_options = [0.5, 1.0, 2.0, 5.0]
            prev_interval = float(st.session_state.get("cfg_packet_interval", 1.0))
            int_idx = interval_options.index(prev_interval) if prev_interval in interval_options else 1
            packet_interval = st.selectbox(
                "Packet Generation Interval",
                interval_options,
                index=int_idx,
                format_func=lambda x: f"{int(x)} second" if x == 1.0 else (f"{int(x)} seconds" if x >= 2.0 else f"{x} seconds"),
                key="cfg_packet_interval"
            )
        with traf_c3:
            if valid_source_ids:
                prev_src = st.session_state.get("cfg_source_node_id")
                src_idx = valid_source_ids.index(prev_src) if prev_src in valid_source_ids else 0
                selected_source_id = st.selectbox(
                    "Source Sensor",
                    valid_source_ids,
                    index=src_idx,
                    format_func=lambda nid: f"Node {nid} — {graph.nodes[nid].name} ({graph.nodes[nid].energy:.0f}J)",
                    key="cfg_source_node_id"
                )
            else:
                selected_source_id = None
                st.error("No valid Source node available.")

        # Initial Route Configuration (Step 8.2.1 Part B - Option A)
        route_mode_label = st.radio(
            "Initial Route Configuration",
            [
                "Automatic Initial Route (NS-3 VBF + Heuristic Q-Learning)",
                "Manual Initial Route Selection"
            ],
            index=1 if st.session_state.get("cfg_initial_route_mode_ui") == "Manual Initial Route Selection" else 0,
            horizontal=True,
            key="cfg_initial_route_mode_ui"
        )
        initial_route_mode = "manual" if route_mode_label.startswith("Manual") else "auto"

        requested_manual_route: Optional[List[int]] = None
        manual_route_valid = True
        manual_route_errors: List[str] = []

        if initial_route_mode == "manual":
            if selected_source_id is not None and sink_node_id is not None:
                discovered_routes = graph.find_all_simple_paths(selected_source_id, sink_node_id, max_paths=25)
                use_custom_input = st.checkbox(
                    "Enter custom node sequence manually",
                    value=bool(st.session_state.get("cfg_use_custom_route_str", False)),
                    key="cfg_use_custom_route_str"
                )
                if not use_custom_input:
                    if discovered_routes:
                        route_strs = [" -> ".join([f"Node {nid}" for nid in r]) for r in discovered_routes]
                        builder_pref = st.session_state.get("builder_selected_route")
                        def_route_idx = discovered_routes.index(builder_pref) if builder_pref in discovered_routes else 0
                        chosen_idx = st.selectbox(
                            "Requested Initial Route",
                            options=list(range(len(discovered_routes))),
                            index=def_route_idx,
                            format_func=lambda idx: f"{route_strs[idx]} ({len(discovered_routes[idx]) - 1} hops)",
                            key="cfg_manual_route_select_idx"
                        )
                        requested_manual_route = discovered_routes[chosen_idx]
                    else:
                        manual_route_valid = False
                        manual_route_errors = [f"No path from Node {selected_source_id} to Sink {sink_node_id}."]
                else:
                    default_custom = ",".join(str(x) for x in (discovered_routes[0] if discovered_routes else [selected_source_id, sink_node_id]))
                    custom_route_text = st.text_input(
                        "Custom Node Sequence",
                        value=st.session_state.get("cfg_custom_route_text", default_custom),
                        key="cfg_custom_route_text"
                    )
                    tokens = [tok.strip() for tok in re.split(r"[,>\-\s]+", custom_route_text) if tok.strip()]
                    try:
                        requested_manual_route = [int(tok) for tok in tokens]
                    except ValueError:
                        manual_route_valid = False
                        manual_route_errors = ["Route must contain only integer node IDs."]
                        requested_manual_route = None

                if requested_manual_route is not None:
                    manual_route_valid, manual_route_errors, manual_route_warnings = graph.validate_manual_route(
                        requested_manual_route,
                        source_id=selected_source_id,
                        sink_id=sink_node_id
                    )
                    for err in manual_route_errors:
                        st.error(err)
                    for warn in manual_route_warnings:
                        st.warning(warn)

                st.caption("NS-3 VBF independently chooses runtime forwarding hops; your selection is recorded as the Requested Initial Route.")
            else:
                manual_route_valid = False
                manual_route_errors = ["Valid Source and Sink nodes are required."]

        # Engine Options
        auto_min_dur = compute_sufficient_sim_duration(int(packet_count), float(packet_interval), 60.0)
        default_dur_val = max(float(st.session_state.get("cfg_sim_duration", 60.0)), auto_min_dur)

        eng_c1, eng_c2, eng_c3 = st.columns([1.2, 1.2, 1.6])
        with eng_c1:
            sim_duration = st.number_input(
                "Max Duration (s)",
                min_value=5.0,
                max_value=6000.0,
                value=min(6000.0, float(default_dur_val)),
                step=5.0,
                key="cfg_sim_duration"
            )
        with eng_c2:
            sim_seed = st.number_input(
                "Random Seed",
                min_value=1,
                max_value=999999,
                value=int(st.session_state.get("cfg_sim_seed", 10)),
                step=1,
                key="cfg_sim_seed"
            )
        with eng_c3:
            sim_rl_weight = st.slider(
                "RL Weight",
                min_value=0.0,
                max_value=1.0,
                value=float(st.session_state.get("cfg_sim_rl_weight", 0.08)),
                step=0.01,
                key="cfg_sim_rl_weight"
            )

        flag_c1, flag_c2 = st.columns(2)
        with flag_c1:
            sim_self_healing = st.checkbox(
                "Enable Self-Healing Rerouting",
                value=bool(st.session_state.get("cfg_sim_self_healing", True)),
                key="cfg_sim_self_healing"
            )
        with flag_c2:
            sim_continuous_learning = st.checkbox(
                "Continuous Online Learning",
                value=bool(st.session_state.get("cfg_sim_continuous_learning", True)),
                key="cfg_sim_continuous_learning"
            )

    effective_dur_preview = compute_sufficient_sim_duration(int(packet_count), float(packet_interval), float(sim_duration))
    derived_traffic_load = "high" if float(packet_interval) <= 0.5 else "normal"

    # Run Action Bar
    req_route_str = (
        " -> ".join(f"Node {x}" for x in requested_manual_route)
        if (initial_route_mode == "manual" and requested_manual_route)
        else "Automatic (VBF)"
    )
    run_c1, run_c2 = st.columns([1.4, 3.6])
    with run_c1:
        btn_run = st.button(
            "▶ Run NS-3 Simulation",
            type="primary",
            use_container_width=True,
            key="btn_run_ns3_sim"
        )
    with run_c2:
        st.markdown(
            f"<div style='font-size:0.82rem; color:{COLOR_MUTED_TEXT}; padding-top:8px;'>"
            f"Topology: <strong style='color:{COLOR_OFF_WHITE};'>{graph.name}</strong> &bull; "
            f"Source: <strong style='color:{COLOR_LIME_ACCENT};'>Node {selected_source_id}</strong> &rarr; Sink: <strong style='color:{COLOR_WARM_SAND};'>Node {sink_node_id}</strong> &bull; "
            f"<strong style='color:{COLOR_LIME_ACCENT};'>{int(packet_count)} pkts @ {packet_interval}s</strong> &bull; "
            f"Initial Route: <code>{req_route_str}</code>"
            f"</div>",
            unsafe_allow_html=True
        )

    # Trigger Simulation Execution
    auto_start = st.session_state.pop("sim_auto_start", False)
    if btn_run or auto_start:
        if initial_route_mode == "manual" and not manual_route_valid:
            st.session_state.sim_alert = (
                "error",
                f"<strong>Invalid Manual Initial Route:</strong> {' &bull; '.join(manual_route_errors)}"
            )
            st.rerun()

        current_config = {
            "sim_duration": float(effective_dur_preview),
            "seed": int(sim_seed),
            "traffic_load": derived_traffic_load,
            "packet_count": int(packet_count),
            "packet_interval": float(packet_interval),
            "source_node_id": selected_source_id,
            "sink_node_id": sink_node_id,
            "initial_route_mode": initial_route_mode,
            "requested_initial_route": list(requested_manual_route) if (initial_route_mode == "manual" and requested_manual_route) else None,
            "self_healing": bool(sim_self_healing),
            "continuous_learning": bool(sim_continuous_learning),
            "rl_weight": float(sim_rl_weight),
            "use_16_states": True
        }

        if not sim_continuous_learning:
            if os.path.isfile(DEFAULT_PRETRAINED_QTABLE_PATH):
                current_config["load_qtable_path"] = DEFAULT_PRETRAINED_QTABLE_PATH
            else:
                st.session_state.sim_alert = (
                    "error",
                    f"<strong>Missing Pretrained Q-Table:</strong> Could not find file at <code>{DEFAULT_PRETRAINED_QTABLE_PATH}</code>."
                )
                st.rerun()

        is_ns3_valid, ns3_errors, _ = validate_graph_for_ns3(graph, active_source_id=selected_source_id)
        if not is_ns3_valid:
            st.session_state.sim_alert = (
                "error",
                f"<strong>Cannot Execute NS-3 Simulation:</strong> {' &bull; '.join(ns3_errors)}"
            )
            st.rerun()

        if is_simulation_running():
            st.session_state.sim_alert = (
                "warning",
                "<strong>Simulation Busy:</strong> Another NS-3 simulation process is currently running."
            )
            st.rerun()

        clean_label = graph.name.lower().replace(" ", "_").replace("-", "_")[:25]
        start_ok, start_msg, ctx = start_ns3_simulation_async(
            topology=graph,
            config=current_config,
            run_label=f"web_{clean_label}"
        )

        if start_ok and ctx is not None:
            st.session_state.active_sim_context = ctx
            st.session_state.last_run_config = current_config
            st.session_state.last_sim_graph_name = graph.name
            st.session_state.last_sim_topology_dict = graph.to_dict()
            st.session_state.sim_status = "RUNNING"
            st.session_state.sim_alert = (
                "info",
                f"<strong>NS-3 Simulation Running:</strong> Streaming live telemetry to <code>{ctx.output_dir}</code>..."
            )
            st.rerun()
        else:
            st.session_state.sim_alert = ("error", f"<strong>Failed to start simulation:</strong> {start_msg}")
            st.rerun()

    if st.session_state.get("sim_alert"):
        alert_type, alert_html = st.session_state.sim_alert
        render_alert(alert_html, alert_type=alert_type)

    # Yes / No Save Confirmation Workflow for completed simulations (Step 8.2.3)
    if not is_active_running:
        post_sim_res = st.session_state.get("last_sim_result")
        post_parsed = st.session_state.get("last_parsed_data") or {}
        post_cfg = st.session_state.get("last_run_config") or {}
        if isinstance(post_sim_res, dict) and str(post_sim_res.get("status", "")).upper() in (
            "SUCCESS", "COMPLETED", "FAILED", "EXECUTION_ERROR", "CANCELLED", "TIMEOUT"
        ):
            decisions = st.session_state.setdefault("sim_save_decisions", {})
            run_key = str(post_sim_res.get("output_dir") or post_sim_res.get("log_path") or id(post_sim_res))
            decision = decisions.get(run_key)
            if decision is None:
                st.markdown(
                    f"""
                    <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid {COLOR_LIME_ACCENT}; border-radius:8px; padding:12px 16px; margin:8px 0;">
                        <strong style="color:{COLOR_LIME_ACCENT}; font-size:0.95rem;">Save Completed Simulation to Persistent History?</strong>
                        <div style="color:{COLOR_OFF_WHITE}; font-size:0.84rem; margin-top:4px;">
                            Choose <strong>Yes</strong> to permanently store the topology, metrics, routes, Q-tables, energy records, and full event logs with a new serial number, or <strong>No</strong> to discard from history.
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )
                sv_c1, sv_c2, _sv_pad = st.columns([1.4, 1.4, 2.2])
                with sv_c1:
                    if st.button("Yes — Save Simulation", type="primary", use_container_width=True, key="btn_save_sim_yes"):
                        topo_snap = st.session_state.get("last_sim_topology_dict") or graph.to_dict()
                        init_qt = None
                        if post_cfg.get("load_qtable_path"):
                            init_qt = load_pretrained_q_table_dict(post_cfg.get("load_qtable_path"))
                        out_dir_snap = post_sim_res.get("output_dir", "")
                        cmap_snap = build_container_index_to_node_id_map(graph=graph, output_dir=out_dir_snap)
                        save_store_dir = st.session_state.get("saved_sims_dir_override") or DEFAULT_SAVED_SIMS_DIR
                        ok_sv, msg_sv, manifest = save_confirmed_simulation(
                            graph_or_dict=topo_snap,
                            config=post_cfg,
                            sim_result=post_sim_res,
                            parsed_data=post_parsed,
                            store_dir=save_store_dir,
                            initial_q_table=init_qt,
                            container_map=cmap_snap
                        )
                        if ok_sv and manifest:
                            decisions[run_key] = ("saved", manifest["serial_label"])
                            st.session_state.sim_alert = (
                                "success",
                                f"<strong>Saved to Simulation History:</strong> Recorded permanently as <code>{manifest['serial_label']}</code>."
                            )
                        else:
                            st.session_state.sim_alert = ("error", f"<strong>Save Failed:</strong> {msg_sv}")
                        st.rerun()
                with sv_c2:
                    if st.button("No — Do Not Save", use_container_width=True, key="btn_save_sim_no"):
                        decisions[run_key] = ("discarded", None)
                        st.session_state.sim_alert = (
                            "info",
                            "Simulation was <strong>not</strong> added to persistent Simulation History."
                        )
                        st.rerun()
            elif decision[0] == "saved":
                st.caption(f"Saved permanently to Simulation History as **{decision[1]}**.")
            elif decision[0] == "discarded":
                st.caption("Not saved to persistent Simulation History.")

    st.markdown("---")

    # -----------------------------------------------------------------
    # Active Streaming Mode vs Completed / Idle Mode (Strict 4-Section Layout)
    # -----------------------------------------------------------------
    if is_active_running and active_ctx is not None:
        render_live_simulation_monitor(active_ctx, graph, st.session_state.get("last_run_config", {}))
    else:
        parsed_data = st.session_state.get("last_parsed_data") or {}
        sim_res = st.session_state.get("last_sim_result") or {}
        last_cfg = st.session_state.get("last_run_config") or {}
        run_output_dir = sim_res.get("output_dir", "") if isinstance(sim_res, dict) else ""
        run_log_path = sim_res.get("log_path", "") if isinstance(sim_res, dict) else ""

        container_map = build_container_index_to_node_id_map(graph=graph, output_dir=run_output_dir)
        events = parsed_data.get("events", []) if isinstance(parsed_data, dict) else []
        metrics = parsed_data.get("metrics", {}) if isinstance(parsed_data, dict) else {}
        node_energy = parsed_data.get("node_energy", {}) if isinstance(parsed_data, dict) else {}
        q_updates = parsed_data.get("q_updates", []) if isinstance(parsed_data, dict) else []
        dumped_q_table = parsed_data.get("q_table") if isinstance(parsed_data, dict) else None
        qtable_node_str = extract_qtable_node_id(run_log_path, parsed_data) if parsed_data else None
        dumped_nid = int(qtable_node_str) if (qtable_node_str and qtable_node_str.isdigit()) else None

        player_dur = float(last_cfg.get("sim_duration") or effective_dur_preview)

        # 1. Live Network Simulation
        _render_live_network_section(
            graph=graph,
            routing_info=routing_info,
            events=events,
            metrics=metrics,
            node_energy=node_energy,
            config=last_cfg,
            sim_duration=player_dur,
            is_running=False
        )

        st.markdown("---")
        # 2. Live Q-table — Node-wise View & 3. Latest Q-value Update
        _render_node_wise_q_table_and_latest_update(
            graph=graph,
            container_map=container_map,
            q_updates=q_updates,
            events=events,
            config=last_cfg,
            dumped_q_table=dumped_q_table,
            dumped_node_id=dumped_nid,
            widget_key_suffix="post"
        )

        st.markdown("---")
        # 4. Reference State Table
        _render_reference_state_table()

    # Navigation Footer
    st.markdown("---")
    foot_c1, foot_c2 = st.columns([1, 1])
    with foot_c1:
        if st.button("<< Modify Topology in Builder", key="btn_modify_topo"):
            set_active_section("Build Network")
            st.rerun()
    with foot_c2:
        if st.button("View Simulation History & Benchmarks >>", use_container_width=True, key="btn_view_benchmarks"):
            set_active_section("Tested Results")
            st.rerun()

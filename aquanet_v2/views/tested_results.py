"""
tested_results.py - Section 4: Training History & Persistent Simulation History for AquaNet v2.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Training History Corpus Inspector + Step 8.2.3 Detailed Simulation Results & Route Replay

Strict Theme Requirement: NO BLUE. Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import os
import re
import hashlib
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from typing import Dict, Any, List, Optional, Tuple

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
    render_badge,
    set_active_section,
)
from components.sim_player import render_sim_player_html
from utils.ns3_results_parser import (
    reconstruct_q_table_from_updates,
    METRIC_UNAVAILABLE,
)
from utils.rl_state_decoder import ACTION_NAMES
from utils.experiment_store import (
    DEFAULT_SAVED_SIMS_DIR,
    list_saved_simulations,
    load_saved_simulation,
    reconstruct_saved_topology,
    analyze_experiment_routes,
    compute_experiment_throughput,
    build_chronological_event_log,
    resolve_node_identifier,
)

_ACTION_COLS = {0: "FORWARD", 1: "DEFER", 2: "AVOID"}
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_RESULTS_P10_DIR = os.path.join(_PROJECT_ROOT, "results_p10_recovery")


def _arrow_safe_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalizes DataFrame columns to avoid PyArrow mixed-type serialization errors."""
    if df is None or df.empty:
        return pd.DataFrame()
    safe = df.copy()
    for col in safe.columns:
        if safe[col].dtype == object:
            safe[col] = safe[col].fillna("-").astype(str)
    return safe


def _safe_read_csv(filepath: str) -> pd.DataFrame:
    if not os.path.isfile(filepath):
        return pd.DataFrame()
    try:
        return pd.read_csv(filepath)
    except Exception:
        return pd.DataFrame()


def load_training_qtable_file(filepath: str, label: str, description: str = "") -> Optional[Dict[str, Any]]:
    """Loads a genuine NS-3 saved Q-table text artifact in read-only mode."""
    if not os.path.isfile(filepath):
        return None
    try:
        with open(filepath, "rb") as fb:
            raw_bytes = fb.read()
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
    except Exception:
        return None

    model_type: Optional[str] = None
    q_values: Dict[Tuple[int, int], float] = {}
    cand_values: Dict[int, float] = {}

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("MODEL "):
            model_type = line.split(None, 1)[1].strip()
        elif line.startswith("Q "):
            parts = line.split()
            if len(parts) >= 4:
                try:
                    q_values[(int(parts[1]), int(parts[2]))] = float(parts[3])
                except ValueError:
                    pass
        elif line.startswith("CAND "):
            parts = line.split()
            if len(parts) >= 3:
                try:
                    cand_values[int(parts[1])] = float(parts[2])
                except ValueError:
                    pass

    max_state = max((s for s, _ in q_values.keys()), default=-1)
    state_count = (max_state + 1) if max_state >= 0 else 0
    if not model_type:
        model_type = f"{state_count}_STATE" if state_count > 0 else "UNKNOWN"
    q_rows = []
    non_zero_q = []
    for s in range(state_count):
        f_val = q_values.get((s, 0), 0.0)
        d_val = q_values.get((s, 1), 0.0)
        a_val = q_values.get((s, 2), 0.0)
        q_rows.append({
            "State": f"S{s}",
            "FORWARD (a=0)": f"{f_val:.6f}",
            "DEFER (a=1)": f"{d_val:.6f}",
            "AVOID (a=2)": f"{a_val:.6f}",
        })
        for a_idx, val in ((0, f_val), (1, d_val), (2, a_val)):
            if abs(val) > 1e-12:
                non_zero_q.append({
                    "State": f"S{s}",
                    "Action": _ACTION_COLS.get(a_idx, str(a_idx)),
                    "Q-Value": f"{val:.6f}",
                })

    cand_rows = []
    non_zero_cand = []
    for cid in sorted(cand_values.keys()):
        c_val = cand_values[cid]
        cand_rows.append({"Candidate_ID": f"CAND_{cid}", "Q-Value": f"{c_val:.6f}"})
        if abs(c_val) > 1e-12:
            non_zero_cand.append({"Candidate_ID": f"CAND_{cid}", "Q-Value": f"{c_val:.6f}"})

    return {
        "label": label,
        "description": description,
        "path": filepath,
        "model_type": model_type,
        "state_count": state_count,
        "cand_count": len(cand_values),
        "non_zero_q_count": len(non_zero_q),
        "non_zero_cand_count": len(non_zero_cand),
        "sha256": sha256_hex,
        "q_df": pd.DataFrame(q_rows),
        "non_zero_q_df": pd.DataFrame(non_zero_q),
        "cand_df": pd.DataFrame(cand_rows),
        "non_zero_cand_df": pd.DataFrame(non_zero_cand),
    }


def parse_pretrain_log_config(log_path: str) -> Dict[str, Any]:
    """Extracts verified NS-3 simulation and Q-learning initialization config from pretrain_dense.log."""
    info: Dict[str, Any] = {
        "available": False,
        "path": log_path,
        "sim_mode": {},
        "q_init": {},
        "init_nodes": [],
        "line_count": 0,
    }
    if not os.path.isfile(log_path):
        return info
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception:
        return info

    info["available"] = True
    info["line_count"] = len(lines)
    kv_pattern = re.compile(r"([A-Za-z0-9_]+)=([^\s]+)")

    for line in lines[:80]:
        s = line.strip()
        if s.startswith("[SIM-MODE]") and not info["sim_mode"]:
            info["sim_mode"] = dict(kv_pattern.findall(s))
        elif s.startswith("[Q-TABLE-INIT]") and not info["q_init"]:
            parsed = dict(kv_pattern.findall(s))
            parsed.pop("Node", None)
            info["q_init"] = parsed
        elif s.startswith("[INIT-NODE]"):
            info["init_nodes"].append(dict(kv_pattern.findall(s)))
    return info


def load_training_history_data(results_root: Optional[str] = None) -> Dict[str, Any]:
    """Loads genuine read-only training corpora, summaries, logs metadata, and trained Q-tables."""
    root = results_root or DEFAULT_RESULTS_P10_DIR

    fc_dir = os.path.join(root, "final_comparison")
    gen_dir = os.path.join(root, "generalisation")
    cl_dir = os.path.join(root, "continuous_learning_corrected")
    ms_dir = os.path.join(root, "multiseed")
    audit_dir = os.path.join(root, "algorithm_audit")
    dash_dir = os.path.join(root, "dashboard_runs")

    fc_runs = _safe_read_csv(os.path.join(fc_dir, "final_comparison_runs.csv"))
    fc_summary = _safe_read_csv(os.path.join(fc_dir, "final_comparison_summary.csv"))
    fc_cov = _safe_read_csv(os.path.join(fc_dir, "state_action_coverage.csv"))

    gen_runs = _safe_read_csv(os.path.join(gen_dir, "generalisation_runs.csv"))
    gen_summary = _safe_read_csv(os.path.join(gen_dir, "generalisation_summary.csv"))
    gen_unseen = _safe_read_csv(os.path.join(gen_dir, "unseen_topology_results.csv"))
    gen_cov = _safe_read_csv(os.path.join(gen_dir, "state_action_coverage.csv"))

    cl_runs = _safe_read_csv(os.path.join(cl_dir, "continuous_learning_runs.csv"))
    cl_summary = _safe_read_csv(os.path.join(cl_dir, "continuous_learning_summary.csv"))
    cl_progress = _safe_read_csv(os.path.join(cl_dir, "q_learning_progress.csv"))

    ms_runs = _safe_read_csv(os.path.join(ms_dir, "multiseed_runs.csv"))
    ms_summary = _safe_read_csv(os.path.join(ms_dir, "multiseed_summary_statistics.csv"))

    audit_verif = _safe_read_csv(os.path.join(audit_dir, "training_eval_verification.csv"))
    audit_traj = _safe_read_csv(os.path.join(audit_dir, "q_value_trajectory.csv"))

    pretrain_cfg = parse_pretrain_log_config(os.path.join(gen_dir, "pretrain_dense.log"))

    # Count actual archived .log files across non-dashboard training/evaluation suites
    log_dirs = [
        ("final_comparison/logs", os.path.join(fc_dir, "logs")),
        ("generalisation/logs_continuous", os.path.join(gen_dir, "logs_continuous")),
        ("generalisation/logs_frozen", os.path.join(gen_dir, "logs_frozen")),
        ("generalisation/logs_unseen", os.path.join(gen_dir, "logs_unseen")),
        ("continuous_learning_corrected/logs", os.path.join(cl_dir, "logs")),
        ("multiseed/logs", os.path.join(ms_dir, "logs")),
    ]
    suite_log_counts: Dict[str, int] = {}
    for lbl, dpath in log_dirs:
        if os.path.isdir(dpath):
            suite_log_counts[lbl] = sum(1 for fn in os.listdir(dpath) if fn.endswith(".log"))
        else:
            suite_log_counts[lbl] = 0
    if pretrain_cfg.get("available"):
        suite_log_counts["generalisation/pretrain_dense.log"] = 1

    # Exact counts derived directly from the CSV rows (never hardcoded)
    fc_count = int(len(fc_runs))
    gen_count = int(len(gen_runs))
    cl_count = int(len(cl_runs))
    ms_count = int(len(ms_runs))
    total_csv_runs = fc_count + gen_count + cl_count + ms_count

    fc_cont_count = fc_count  # All 4 configs in final_comparison record positive Q_Updates_Total
    gen_cont_count = int((gen_runs["mode"].astype(str).str.upper() == "CONTINUOUS").sum()) if ("mode" in gen_runs.columns and not gen_runs.empty) else 0
    cl_cont_count = int((cl_runs["mode"].astype(str).str.upper() == "CONTINUOUS").sum()) if ("mode" in cl_runs.columns and not cl_runs.empty) else 0
    total_continuous_runs = fc_cont_count + gen_cont_count + cl_cont_count

    fc_q_updates = int(fc_runs["Q_Updates_Total"].fillna(0).sum()) if ("Q_Updates_Total" in fc_runs.columns and not fc_runs.empty) else 0
    gen_q_updates = int(gen_runs["q_updates"].fillna(0).sum()) if ("q_updates" in gen_runs.columns and not gen_runs.empty) else 0
    cl_q_updates = int(cl_runs["q_updates_count"].fillna(0).sum()) if ("q_updates_count" in cl_runs.columns and not cl_runs.empty) else 0
    total_q_updates = fc_q_updates + gen_q_updates + cl_q_updates

    # Count unique log files across non-dashboard folders in results_p10_recovery
    non_dash_logs = 0
    if os.path.isdir(root):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d != "dashboard_runs"]
            non_dash_logs += sum(1 for fn in filenames if fn.endswith(".log"))

    # Preserved trained Q-tables on disk
    qtable_specs = [
        (
            "Default Pretrained Q-Table (p10_4_5_trained_qtable.txt)",
            os.path.join(dash_dir, "_validation_topologies", "p10_4_5_trained_qtable.txt"),
            "Used by AquaNet v2 when Continuous Online Learning is disabled (16-state model).",
        ),
        (
            "Algorithm Audit Q-Table (trained_qtable.txt)",
            os.path.join(audit_dir, "trained_qtable.txt"),
            "SHA-256 verified training/freeze reference model from algorithm_audit (16-state).",
        ),
        (
            "Generalisation Pretrain Q-Table (dense_trained.txt)",
            os.path.join(gen_dir, "qtables", "dense_trained.txt"),
            "Trained from dense-topology pretraining run pretrain_dense.log (8-state).",
        ),
        (
            "Validation Training Q-Table (val_training_20261115_000252)",
            os.path.join(dash_dir, "val_training_20261115_000252", "trained_qtable.txt"),
            "Preserved validation-run 16-state Q-table checkpoint.",
        ),
    ]
    qtables = []
    for lbl, path, desc in qtable_specs:
        qt = load_training_qtable_file(path, lbl, desc)
        if qt is not None:
            qtables.append(qt)

    corpus_rows = [
        {
            "Suite": "Final Comparison (P10.2.11)",
            "CSV_File": "final_comparison/final_comparison_runs.csv",
            "Total_Runs": fc_count,
            "Continuous_RL_Runs": fc_cont_count,
            "Recorded_Q_Updates": fc_q_updates,
            "Archived_Logs": suite_log_counts.get("final_comparison/logs", 0),
            "Scope": "4 Configs (A/B/C/D) x 4 Topologies x 4 Conditions x 10 Seeds",
        },
        {
            "Suite": "Generalisation & Pretraining (P10.2.9)",
            "CSV_File": "generalisation/generalisation_runs.csv",
            "Total_Runs": gen_count,
            "Continuous_RL_Runs": gen_cont_count,
            "Recorded_Q_Updates": gen_q_updates,
            "Archived_Logs": (
                suite_log_counts.get("generalisation/logs_continuous", 0)
                + suite_log_counts.get("generalisation/logs_frozen", 0)
                + suite_log_counts.get("generalisation/logs_unseen", 0)
                + suite_log_counts.get("generalisation/pretrain_dense.log", 0)
            ),
            "Scope": "240 main matrix + 30 unseen topology runs (+ pretrain_dense.log)",
        },
        {
            "Suite": "Continuous vs. Frozen Learning (P10.2.7)",
            "CSV_File": "continuous_learning_corrected/continuous_learning_runs.csv",
            "Total_Runs": cl_count,
            "Continuous_RL_Runs": cl_cont_count,
            "Recorded_Q_Updates": cl_q_updates,
            "Archived_Logs": suite_log_counts.get("continuous_learning_corrected/logs", 0),
            "Scope": "40 CONTINUOUS + 40 FROZEN runs across 4 failure scenarios (+ 15,045 step ledger rows)",
        },
        {
            "Suite": "Multi-Seed Robustness (P10.2.5)",
            "CSV_File": "multiseed/multiseed_runs.csv",
            "Total_Runs": ms_count,
            "Continuous_RL_Runs": 0,
            "Recorded_Q_Updates": 0,
            "Archived_Logs": suite_log_counts.get("multiseed/logs", 0),
            "Scope": "120 runs (Baseline P10.2.2, Heuristic-Only, Improved P10.2.4)",
        },
    ]

    return {
        "results_root": root,
        "available": os.path.isdir(root) and total_csv_runs > 0,
        "total_csv_runs": total_csv_runs,
        "total_continuous_runs": total_continuous_runs,
        "total_q_updates": total_q_updates,
        "non_dash_logs": non_dash_logs,
        "fc_count": fc_count,
        "gen_count": gen_count,
        "cl_count": cl_count,
        "ms_count": ms_count,
        "cl_progress_rows": int(len(cl_progress)),
        "corpus_df": pd.DataFrame(corpus_rows),
        "pretrain_cfg": pretrain_cfg,
        "fc_runs": fc_runs,
        "fc_summary": fc_summary,
        "fc_cov": fc_cov,
        "gen_runs": gen_runs,
        "gen_summary": gen_summary,
        "gen_unseen": gen_unseen,
        "gen_cov": gen_cov,
        "cl_runs": cl_runs,
        "cl_summary": cl_summary,
        "cl_progress": cl_progress,
        "ms_runs": ms_runs,
        "ms_summary": ms_summary,
        "audit_verif": audit_verif,
        "audit_traj": audit_traj,
        "qtables": qtables,
    }


def _fmt_metric_val(metric_obj: Any, suffix: str = "", decimals: Optional[int] = None) -> Tuple[str, str]:
    """Formats a metric dict cleanly, distinguishing genuine zero from unavailable."""
    if not isinstance(metric_obj, dict):
        return ("Unavailable", "unavailable")
    val = metric_obj.get("value")
    prov = str(metric_obj.get("provenance", METRIC_UNAVAILABLE))
    if val is None or prov == METRIC_UNAVAILABLE:
        return ("Unavailable (Not recorded)", "unavailable")
    if decimals is not None and isinstance(val, (int, float)):
        return (f"{float(val):.{decimals}f}{suffix}", prov)
    return (f"{val}{suffix}", prov)


def _status_badge_html(status_str: str) -> str:
    st_low = str(status_str).lower()
    if st_low == "completed":
        bg, col, brd = "rgba(197,216,109,0.16)", COLOR_LIME_ACCENT, COLOR_LIME_ACCENT
    elif st_low == "cancelled":
        bg, col, brd = "rgba(229,168,117,0.18)", COLOR_WARM_SAND, COLOR_WARM_SAND
    else:
        bg, col, brd = "rgba(217,108,99,0.20)", COLOR_FAILURE_RED, COLOR_FAILURE_RED
    return (
        f"<span style='background:{bg}; color:{col}; border:1px solid {brd}; "
        f"padding:2px 8px; border-radius:4px; font-size:0.75rem; font-weight:700;'>"
        f"{status_str}</span>"
    )


def _q_dict_to_df(q_dict: Dict[Any, Dict[str, float]]) -> pd.DataFrame:
    rows = []
    for s_id in range(16):
        row = q_dict.get(str(s_id)) or q_dict.get(s_id) or {"FWD": 0.0, "DEF": 0.0, "AVD": 0.0}
        rows.append({
            "State": s_id,
            "FORWARD": round(float(row.get("FWD", 0.0)), 4),
            "DEFER": round(float(row.get("DEF", 0.0)), 4),
            "AVOID": round(float(row.get("AVD", 0.0)), 4),
        })
    return pd.DataFrame(rows)


def _render_tab_overview(record: Dict[str, Any], route_info: Dict[str, Any]) -> None:
    metrics = record.get("metrics", {}) or {}
    failure_cfg = record.get("failure_config") or {}
    fn_nodes = failure_cfg.get("failed_nodes") or []
    fn_links = failure_cfg.get("failed_links") or []
    fail_time = failure_cfg.get("failure_time")

    if fn_nodes or fn_links:
        parts = []
        if fn_nodes:
            parts.append("Nodes: " + ", ".join(f"Node {n}" for n in fn_nodes))
        if fn_links:
            parts.append("Links: " + ", ".join(str(l) for l in fn_links))
        fail_cfg_str = f"{'; '.join(parts)} @ t = {fail_time}s"
    else:
        fail_cfg_str = "None (Nominal baseline)"

    src_id = record.get("source_id")
    snk_id = record.get("sink_id")
    src_str = f"Node {src_id}" if src_id is not None else "Not recorded"
    snk_str = f"Node {snk_id}" if snk_id is not None else "Not recorded"
    pkt_cnt = record.get("packet_count")
    pkt_int = record.get("packet_interval")
    pkt_str = f"{pkt_cnt if pkt_cnt is not None else 'Not recorded'} packets @ {pkt_int if pkt_int is not None else 'Auto'}s"

    pdr_txt, _ = _fmt_metric_val(metrics.get("pdr"), "%", decimals=2)
    tx_txt, _ = _fmt_metric_val(metrics.get("source_tx"))
    rx_txt, _ = _fmt_metric_val(metrics.get("sink_rx"))
    loss_txt, _ = _fmt_metric_val(metrics.get("packet_loss"))
    lat_txt, _ = _fmt_metric_val(metrics.get("avg_latency"), "s", decimals=3)
    rec_txt, _ = _fmt_metric_val(metrics.get("recovery_time"), "s", decimals=2)
    eng_txt, _ = _fmt_metric_val(metrics.get("total_energy_consumed"), " J", decimals=2)

    overview_rows = [
        {"Field": "Serial Number", "Value": str(record.get("serial_label", "-"))},
        {"Field": "Simulation ID", "Value": str(record.get("simulation_id", "-"))},
        {"Field": "Date & Time", "Value": str(record.get("sim_timestamp", "-")).replace("T", " ")},
        {"Field": "Status", "Value": str(record.get("status", "-"))},
        {"Field": "Topology Name", "Value": str(record.get("topology_name", "-"))},
        {"Field": "Network Node Count", "Value": f"{record.get('node_count', '-')} nodes ({record.get('link_count', '-')} links)"},
        {"Field": "Source & Sink", "Value": f"{src_str} → {snk_str}"},
        {"Field": "Packet Count & Interval", "Value": pkt_str},
        {"Field": "Simulation Duration", "Value": f"{record.get('sim_duration', '-')} s (wall: {record.get('wall_duration_seconds', '-')} s)"},
        {"Field": "Learning Mode", "Value": f"{record.get('learning_mode', '-')} ({record.get('pretrained_qtable_identity', '-')})"},
        {"Field": "Self-Healing Mode", "Value": str(record.get("self_healing_mode", "-"))},
        {"Field": "Scheduled Failure Config", "Value": fail_cfg_str},
    ]
    st.dataframe(pd.DataFrame(overview_rows), use_container_width=True, hide_index=True)

    st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.95rem;'>Overall Performance Summary</strong>", unsafe_allow_html=True)
    m_cols = st.columns(4)
    with m_cols[0]:
        st.metric("PDR", pdr_txt)
        st.metric("Avg Latency", lat_txt)
    with m_cols[1]:
        st.metric("Source TX", tx_txt)
        st.metric("Recovery Time", rec_txt)
    with m_cols[2]:
        st.metric("Sink RX", rx_txt)
        st.metric("Total Energy", eng_txt)
    with m_cols[3]:
        st.metric("Packet Loss", loss_txt)
        st.metric("Reroute Events", str(len(route_info.get("reroute_events", []))))


def _render_tab_network_and_routes(record: Dict[str, Any], route_info: Dict[str, Any]) -> None:
    sim_id = str(record.get("simulation_id", "sim"))
    graph = reconstruct_saved_topology(record)
    if graph is None:
        st.error("Saved topology artifact is missing or unreadable for this simulation.")
        return

    topo_dict = graph.to_dict()
    sim_dur = float(record.get("sim_duration") or 60.0)
    init_obs = route_info.get("initial_observed_route") or []
    alt_obs = route_info.get("alternate_observed_route") or []
    req_mode = route_info.get("requested_route_mode", "auto")
    req_route = route_info.get("requested_initial_route")

    req_route_str = (
        " → ".join(f"Node {x}" for x in req_route)
        if (req_mode == "manual" and req_route)
        else "Automatic (VBF + RL)"
    )
    init_obs_str = " → ".join(f"Node {x}" for x in init_obs) if init_obs else "Not recorded in NS-3 events"
    alt_obs_str = " → ".join(f"Node {x}" for x in alt_obs) if alt_obs else "No alternative recovery route recorded"

    # Route provenance summary (strict separation of requested vs observed)
    st.markdown(
        f"""
        <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; border-radius:8px; padding:12px 14px; margin-bottom:12px; font-size:0.84rem;">
            <div><strong style="color:{COLOR_OFF_WHITE};">Topology:</strong> <span style="color:{COLOR_LIME_ACCENT};">{graph.name}</span> ({len(graph.nodes)} nodes, {len(graph.links)} links)</div>
            <div style="margin-top:4px;"><strong style="color:{COLOR_MUTED_TEXT};">Requested Initial Route:</strong> <code>{req_route_str}</code></div>
            <div style="margin-top:4px;"><strong style="color:{COLOR_LIME_ACCENT};">Actual Initial Route (Before Failure):</strong> <code>{init_obs_str}</code></div>
            <div style="margin-top:4px;"><strong style="color:{COLOR_WARM_SAND};">Actual Recovery Route (After Failure):</strong> <code>{alt_obs_str}</code></div>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Full end-to-end replay (Beginning -> Failure Detection -> Recovery)
    st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.95rem;'>Full Timeline Replay (Beginning → Failure Detection → Self-Healing Recovery)</strong>", unsafe_allow_html=True)
    all_events = route_info.get("all_events") or []
    full_routing = {
        "primary_path": init_obs,
        "recovery_path": alt_obs,
        "has_recovery": bool(alt_obs),
    }
    if all_events:
        full_html = render_sim_player_html(
            graph_dict=topo_dict,
            routing_data=full_routing,
            events=all_events,
            sim_duration=sim_dur,
            auto_play=False,
            canvas_height=510,
            min_time=0.0,
            initial_time=0.0,
        )
        components.html(full_html, height=515, scrolling=False)
    else:
        st.info("No genuine NS-3 simulation events were recorded for full timeline playback.")

    st.markdown("---")

    # 1. Before Failure — Initial Packet Route
    st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.98rem;'>1. Before Failure — Initial Packet Route</strong>", unsafe_allow_html=True)
    pre_events = route_info.get("pre_failure_events") or []
    pre_packets = route_info.get("pre_failure_packets") or []

    if init_obs or pre_events:
        if init_obs:
            st.caption(f"Actual initial path selected by NS-3 before failure: {' → '.join(f'Node {x}' for x in init_obs)}")
        else:
            st.caption("Initial hop path summary was not formed; displaying recorded pre-failure events.")

        pre_end = max([e["time"] for e in pre_events], default=min(sim_dur, 10.0)) + 2.0
        pre_html = render_sim_player_html(
            graph_dict=topo_dict,
            routing_data={"primary_path": init_obs, "recovery_path": [], "has_recovery": False},
            events=pre_events,
            sim_duration=pre_end,
            auto_play=False,
            canvas_height=440,
            min_time=0.0,
            initial_time=0.0,
        )
        components.html(pre_html, height=445, scrolling=False)

        if pre_packets:
            pre_df = pd.DataFrame([
                {
                    "Packet ID": p["Packet ID"],
                    "Start Time (s)": f"{p['Start Time (s)']:.4f}",
                    "Last Hop Time (s)": f"{p['Last Hop Time (s)']:.4f}",
                    "Sink RX Time (s)": f"{p['Sink RX Time (s)']:.4f}" if p["Sink RX Time (s)"] is not None else "Not recorded",
                    "Route Taken": p["Route Taken"],
                }
                for p in pre_packets
            ])
            st.dataframe(pre_df, use_container_width=True, hide_index=True, height=210, key=f"pre_pkts_{sim_id}")
        else:
            st.info("No pre-failure packet forwarding sequences (`[RL-CANDIDATE-SELECT]`) were recorded.")
    else:
        st.info("Before-failure route and packet events were not recorded in this simulation.")

    st.markdown("---")

    # 2. After Failure — Self-Healing Recovery Route
    st.markdown(f"<strong style='color:{COLOR_WARM_SAND}; font-size:0.98rem;'>2. After Failure — Self-Healing Recovery Route</strong>", unsafe_allow_html=True)
    has_failure = route_info.get("has_failure_activity", False)
    failed_obs = route_info.get("failed_nodes_observed") or []
    failed_cfg = route_info.get("failed_nodes_configured") or []
    failed_links_cfg = route_info.get("failed_links_configured") or []
    failed_nodes_disp = failed_obs or failed_cfg

    f_time = route_info.get("first_fault_time")
    d_time = route_info.get("first_detect_time")
    r_time = route_info.get("first_reroute_time")
    r_elapsed = route_info.get("reroute_elapsed_s")

    fail_loc_parts = []
    if failed_nodes_disp:
        fail_loc_parts.append(", ".join(f"Node {n}" for n in failed_nodes_disp))
    if failed_links_cfg:
        fail_loc_parts.append(", ".join(f"Link {l}" for l in failed_links_cfg))
    fail_loc_str = " | ".join(fail_loc_parts) if fail_loc_parts else "No failure recorded"

    fc_cols = st.columns(4)
    with fc_cols[0]:
        st.metric("Failed Node / Link", fail_loc_str)
    with fc_cols[1]:
        st.metric("Failure Time", f"{f_time:.2f}s" if f_time is not None else "Not recorded")
    with fc_cols[2]:
        st.metric("Fault Detection Time", f"{d_time:.2f}s" if d_time is not None else "Not recorded")
    with fc_cols[3]:
        rr_val = f"{r_time:.2f}s" + (f" (+{r_elapsed:.2f}s)" if r_elapsed is not None else "") if r_time is not None else "Not recorded"
        st.metric("Rerouting Time", rr_val)

    post_events = route_info.get("post_failure_events") or []
    post_packets = route_info.get("post_failure_packets") or []

    if has_failure and (post_events or alt_obs):
        if alt_obs:
            st.caption(f"Actual self-healing recovery route selected by NS-3: {' → '.join(f'Node {x}' for x in alt_obs)}")
        else:
            st.caption("No alternative post-failure route path was formed in logged events.")

        t_min_post = max(0.0, (f_time if f_time is not None else (d_time or 0.0)) - 1.0)
        post_end = max([e["time"] for e in post_events], default=t_min_post + 10.0) + 2.0
        post_html = render_sim_player_html(
            graph_dict=topo_dict,
            routing_data={"primary_path": [], "recovery_path": alt_obs, "has_recovery": bool(alt_obs)},
            events=post_events,
            sim_duration=post_end,
            auto_play=False,
            canvas_height=440,
            min_time=t_min_post,
            initial_time=t_min_post,
            preset_failed_nodes=failed_nodes_disp,
            preset_failed_links=failed_links_cfg,
        )
        components.html(post_html, height=445, scrolling=False)

        if post_packets:
            post_df = pd.DataFrame([
                {
                    "Packet ID": p["Packet ID"],
                    "Start Time (s)": f"{p['Start Time (s)']:.4f}",
                    "Last Hop Time (s)": f"{p['Last Hop Time (s)']:.4f}",
                    "Sink RX Time (s)": f"{p['Sink RX Time (s)']:.4f}" if p["Sink RX Time (s)"] is not None else "Dropped / Timed out",
                    "Route Taken": p["Route Taken"],
                    "Mode": p["Mode"],
                }
                for p in post_packets
            ])
            st.dataframe(post_df, use_container_width=True, hide_index=True, height=210, key=f"post_pkts_{sim_id}")
        else:
            st.info("No post-failure packet hops were recorded after failure injection.")
    else:
        st.info("No failure or self-healing recovery route events were recorded in this simulation.")


def _render_tab_performance(record: Dict[str, Any]) -> None:
    metrics = record.get("metrics", {}) or {}
    events = record.get("events", []) or []
    sim_dur = float(record.get("sim_duration") or 60.0)
    tp = compute_experiment_throughput(events, sim_duration=sim_dur)

    spec = [
        ("Total Source Transmissions", metrics.get("source_tx"), "", None),
        ("Packets Received at Sink", metrics.get("sink_rx"), "", None),
        ("Packet Delivery Ratio (PDR)", metrics.get("pdr"), "%", 2),
        ("Packet Loss", metrics.get("packet_loss"), "", None),
        ("Average Latency", metrics.get("avg_latency"), " s", 4),
        ("Recovery Time", metrics.get("recovery_time"), " s", 3),
        ("Route Changes", metrics.get("route_changes"), "", None),
        ("Fault Detections", metrics.get("fault_detections"), "", None),
        ("ACK Timeouts", metrics.get("ack_timeouts"), "", None),
        ("Pre-Failure RX", metrics.get("pre_failure_rx"), "", None),
        ("Post-Failure RX", metrics.get("post_failure_rx"), "", None),
        ("Total Energy Consumed", metrics.get("total_energy_consumed"), " J", 4),
    ]

    rows = []
    for label, m_obj, suffix, dec in spec:
        if label == "Average Latency" and isinstance(m_obj, dict) and m_obj.get("value") is not None:
            v_str, prov = _fmt_metric_val(m_obj, suffix, dec)
            min_v, max_v = m_obj.get("min"), m_obj.get("max")
            extra = f" (min={min_v}s, max={max_v}s)" if (min_v is not None and max_v is not None) else ""
            rows.append({"Metric": label, "Value": f"{v_str}{extra}", "Provenance": prov, "Description": m_obj.get("description", "")})
        else:
            v_str, prov = _fmt_metric_val(m_obj, suffix, dec)
            desc = m_obj.get("description", "Not recorded in simulation output") if isinstance(m_obj, dict) else "Not recorded in simulation output"
            rows.append({"Metric": label, "Value": v_str, "Provenance": prov, "Description": desc})

    tp_val = f"{tp['bps']} bps ({tp['pps']} pkts/s)" if tp.get("bps") is not None else "Unavailable (Not recorded)"
    rows.insert(
        5,
        {
            "Metric": "Throughput",
            "Value": tp_val,
            "Provenance": tp.get("provenance", METRIC_UNAVAILABLE),
            "Description": tp.get("notes", ""),
        },
    )

    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def _render_tab_energy(record: Dict[str, Any]) -> None:
    node_energy = record.get("node_energy", {}) or {}
    if not node_energy:
        st.info("No per-node NS-3 energy records (`Initial / Remaining / Consumed`) were recorded for this simulation.")
        return

    rows = []
    tot_init = 0.0
    tot_rem = 0.0
    tot_con = 0.0
    for nid_raw, info in sorted(node_energy.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        ei = info.get("initial_joules")
        er = info.get("remaining_joules")
        ec = info.get("consumed_joules")
        if ei is not None:
            tot_init += float(ei)
        if er is not None:
            tot_rem += float(er)
        if ec is not None:
            tot_con += float(ec)
        rows.append({
            "Node ID": f"Node {nid_raw}",
            "Role": str(info.get("role", "sensor")).capitalize(),
            "Initial Energy (J)": f"{float(ei):.4f}" if ei is not None else "Unavailable",
            "Remaining Energy (J)": f"{float(er):.4f}" if er is not None else "Unavailable",
            "Energy Consumed (J)": f"{float(ec):.4f}" if ec is not None else "Unavailable",
        })

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Nodes with Energy Data", str(len(rows)))
    with c2:
        st.metric("Total Remaining Energy", f"{tot_rem:.2f} J")
    with c3:
        st.metric("Total Consumed Energy", f"{tot_con:.2f} J")

    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    topo = record.get("topology_dict") or {}
    recorded_nids = {str(k) for k in node_energy.keys()}
    missing = [int(n["id"]) for n in topo.get("nodes", []) if n.get("id") is not None and str(n["id"]) not in recorded_nids]
    if missing:
        st.caption(f"Energy records were unavailable for topology node(s): {', '.join(f'Node {x}' for x in sorted(missing))}.")


def _render_tab_qlearning(record: Dict[str, Any]) -> None:
    sim_id = str(record.get("simulation_id", "sim"))
    raw_cmap = record.get("container_map") or {}
    cmap = {int(k): int(v) for k, v in raw_cmap.items()}
    topo = record.get("topology_dict") or {}
    known_ids = {int(n["id"]) for n in topo.get("nodes", []) if n.get("id") is not None}

    q_updates = record.get("q_updates") or []
    rl_events = record.get("rl_events") or []
    cand_updates = record.get("cand_q_updates") or []
    node_qtables = record.get("node_qtables") or {}
    participating = record.get("participating_nodes") or sorted(
        {int(k) for k in node_qtables.keys() if str(k).isdigit()}
    )

    m1, m2, m3 = st.columns(3)
    with m1:
        st.metric("Learning Mode", str(record.get("learning_mode", "-")))
    with m2:
        st.metric("Total Q-Table Updates", str(len(q_updates)))
    with m3:
        st.metric("Total Reward Events", str(len(rl_events)))

    if not participating:
        st.info("No participating sensor/relay nodes available for per-node Q-table inspection.")
        return

    def _fmt_sel_node(nid: int) -> str:
        nq = node_qtables.get(str(nid)) or {}
        cnt = nq.get("updates_count", 0)
        return f"Node {nid} — {cnt} updates"

    sel_nid = st.selectbox(
        "Select Participating Sensor Node",
        options=participating,
        index=0,
        format_func=_fmt_sel_node,
        key=f"dlg_q_node_{sim_id}",
    )

    # Extract isolated Initial vs Final 16x3 tables strictly for sel_nid
    sel_nq = node_qtables.get(str(sel_nid))
    if sel_nq:
        init_qt = sel_nq.get("initial") or record.get("initial_q_table") or {}
        final_qt = sel_nq.get("final") or init_qt
    else:
        init_qt = record.get("initial_q_table") or {}
        init_int = {int(k): v for k, v in init_qt.items()} if init_qt else None
        node_ups = [u for u in q_updates if resolve_node_identifier(u.get("node_id"), cmap, known_ids) == sel_nid]
        final_qt = reconstruct_q_table_from_updates(node_ups, initial_table=init_int, node_id=None)

    tc1, tc2 = st.columns(2)
    with tc1:
        st.markdown(f"<strong style='color:{COLOR_MUTED_TEXT}; font-size:0.90rem;'>Initial Q-Table — Node {sel_nid} ({record.get('pretrained_qtable_identity', 'Zero-Initialized')})</strong>", unsafe_allow_html=True)
        df_init = _q_dict_to_df(init_qt)
        st.dataframe(df_init.style.format({"FORWARD": "{:.4f}", "DEFER": "{:.4f}", "AVOID": "{:.4f}"}), use_container_width=True, hide_index=True, height=430)

    with tc2:
        st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.90rem;'>Final Q-Table — Node {sel_nid}</strong>", unsafe_allow_html=True)
        df_final = _q_dict_to_df(final_qt)
        st.dataframe(df_final.style.format({"FORWARD": "{:.4f}", "DEFER": "{:.4f}", "AVOID": "{:.4f}"}), use_container_width=True, hide_index=True, height=430)

    # Per-node Q-table updates history
    sel_updates = []
    for u in q_updates:
        rnid = resolve_node_identifier(u.get("node_id"), cmap, known_ids)
        if rnid == sel_nid:
            sel_updates.append({
                "Time (s)": round(float(u.get("time", 0.0)), 4),
                "Node ID": f"Node {rnid}",
                "State": int(u.get("state", 0)),
                "Action": _ACTION_COLS.get(int(u.get("action", 0)), "FORWARD"),
                "Old Q-value": round(float(u.get("old_q", 0.0)), 4),
                "New Q-value": round(float(u.get("new_q", 0.0)), 4),
                "Reward": round(float(u.get("reward", 0.0)), 4),
                "Delta Q": round(float(u.get("delta_q", 0.0)), 4),
            })

    st.markdown(f"<strong style='color:{COLOR_OFF_WHITE}; font-size:0.90rem;'>State &amp; Action Q-Table Updates — Node {sel_nid} ({len(sel_updates)})</strong>", unsafe_allow_html=True)
    if sel_updates:
        st.dataframe(pd.DataFrame(sel_updates), use_container_width=True, hide_index=True, height=240)
    else:
        st.info(f"No `[Q-TABLE-UPDATE]` records occurred for Node {sel_nid} (frozen evaluation mode or node did not complete RL Bellman updates).")

    # Reward history ([ENV-REWARD])
    sel_rewards = []
    for r in rl_events:
        rnid = resolve_node_identifier(r.get("node_id"), cmap, known_ids)
        if rnid == sel_nid:
            act_id = int(r.get("action", 0))
            sel_rewards.append({
                "Time (s)": round(float(r.get("time", 0.0)), 4),
                "Node ID": f"Node {rnid}",
                "State": int(r.get("state", 0)),
                "Action": ACTION_NAMES.get(act_id, str(act_id)),
                "Reward": round(float(r.get("reward", 0.0)), 4),
                "Next State": int(r.get("next_state", 0)),
                "Cumulative Reward": round(float(r.get("cumulative_reward", 0.0)), 4),
            })

    st.markdown(f"<strong style='color:{COLOR_OFF_WHITE}; font-size:0.90rem;'>Reward History — Node {sel_nid} ({len(sel_rewards)})</strong>", unsafe_allow_html=True)
    if sel_rewards:
        st.dataframe(pd.DataFrame(sel_rewards), use_container_width=True, hide_index=True, height=220)
    else:
        st.caption(f"No `[ENV-REWARD]` events recorded for Node {sel_nid}.")

    if cand_updates:
        with st.expander(f"Candidate / Neighbor Q-Updates ({len(cand_updates)})", expanded=False):
            cand_df = pd.DataFrame([
                {
                    "Time (s)": round(float(c.get("time", 0.0)), 4),
                    "Node ID": f"Node {c.get('node_id')}",
                    "Neighbor": f"Node {c.get('neighbor_id')}",
                    "CandState": c.get("cand_state"),
                    "OldQ": round(float(c.get("old_q", 0.0)), 4),
                    "NewQ": round(float(c.get("new_q", 0.0)), 4),
                    "Reward": round(float(c.get("reward", 0.0)), 4),
                }
                for c in cand_updates
            ])
            st.dataframe(cand_df, use_container_width=True, hide_index=True, height=220)


def _render_tab_event_log(record: Dict[str, Any]) -> None:
    sim_id = str(record.get("simulation_id", "sim"))
    all_rows = build_chronological_event_log(record)
    if not all_rows:
        st.info("No chronological events were recorded for this simulation.")
        return

    avail_types = sorted({r["Event Type"] for r in all_rows})
    chosen_types = st.multiselect(
        "Filter Event Types",
        options=avail_types,
        default=avail_types,
        key=f"dlg_ev_filter_{sim_id}",
    )

    filtered = [r for r in all_rows if not chosen_types or r["Event Type"] in chosen_types]
    st.caption(f"Showing {len(filtered)} of {len(all_rows)} chronological NS-3 records.")
    st.dataframe(pd.DataFrame(filtered), use_container_width=True, hide_index=True, height=440)


def render_experiment_detail_tabs(record: Dict[str, Any]) -> None:
    """
    Renders the 6 required detailed inspection tabs for a single saved simulation record:
    Overview, Network & Routes, Performance, Energy, Q-learning, Event Log.
    """
    route_info = analyze_experiment_routes(record)
    tab_ov, tab_net, tab_perf, tab_eng, tab_ql, tab_log = st.tabs([
        "A. Overview",
        "B. Network & Routes",
        "C. Performance",
        "D. Energy",
        "E. Q-learning",
        "F. Event Log",
    ])

    with tab_ov:
        _render_tab_overview(record, route_info)
    with tab_net:
        _render_tab_network_and_routes(record, route_info)
    with tab_perf:
        _render_tab_performance(record)
    with tab_eng:
        _render_tab_energy(record)
    with tab_ql:
        _render_tab_qlearning(record)
    with tab_log:
        _render_tab_event_log(record)


@st.dialog("Simulation Detailed Results", width="large")
def _open_simulation_details_dialog(simulation_id: str, store_dir: str) -> None:
    record = load_saved_simulation(simulation_id, store_dir=store_dir)
    if not record:
        st.error(f"Could not load saved experiment '{simulation_id}'.")
        return

    st.markdown(
        f"""
        <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid {COLOR_LIME_ACCENT}; border-radius:8px; padding:10px 14px; margin-bottom:10px;">
            <span style="color:{COLOR_LIME_ACCENT}; font-weight:800; font-size:1.05rem;">{record.get('serial_label', '')}</span>
            <span style="color:{COLOR_MUTED_TEXT}; font-size:0.85rem;"> &bull; {record.get('topology_name', '')} &bull; {str(record.get('sim_timestamp', '')).replace('T', ' ')}</span>
            <span style="float:right;">{_status_badge_html(str(record.get('status', 'Completed')))}</span>
        </div>
        """,
        unsafe_allow_html=True
    )
    render_experiment_detail_tabs(record)


@st.cache_data(show_spinner=False)
def _cached_training_history_data(results_root: str) -> Dict[str, Any]:
    return load_training_history_data(results_root=results_root)


def _render_training_history_tab() -> None:
    """Renders Tab 1: Genuine archived P10 RL training datasets, hyperparameters, metrics, and Q-tables."""
    results_root = st.session_state.get("results_p10_dir_override") or DEFAULT_RESULTS_P10_DIR
    data = _cached_training_history_data(results_root)

    st.markdown(
        f"""
        <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; padding:14px 16px; border-radius:8px; margin-bottom:14px; display:flex; justify-content:space-between; align-items:center;">
            <div>
                <strong style="color:{COLOR_LIME_ACCENT}; font-size:1.05rem;">RL Training & Evaluation Corpus</strong>
                <div style="color:{COLOR_MUTED_TEXT}; font-size:0.83rem; margin-top:2px;">
                    Archived NS-3 offline/online Q-learning datasets, pretraining logs, performance summaries, and trained Q-tables under <code>results_p10_recovery/</code> (read-only).
                </div>
            </div>
            {render_badge("ARCHIVED TRAINING CORPUS", badge_type="normal")}
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not data.get("available"):
        st.warning(f"No archived training corpus found under `{results_root}`.")
        return

    # 1. Total Simulation & Q-Learning Counts
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric("Archived Suite Runs (CSV)", f"{data['total_csv_runs']:,}")
    with m2:
        st.metric("Continuous Q-Learning Runs", f"{data['total_continuous_runs']:,}")
    with m3:
        st.metric("Recorded Bellman Q-Updates", f"{data['total_q_updates']:,}")
    with m4:
        st.metric("Archived NS-3 Logs", f"{data['non_dash_logs']:,}")

    st.markdown(
        f"""
        <div style="background-color:{COLOR_DEEP_FOREST}; border-left:3px solid {COLOR_WARM_SAND}; padding:10px 14px; border-radius:4px; margin:8px 0 14px 0; font-size:0.83rem; color:{COLOR_OFF_WHITE};">
            <strong style="color:{COLOR_WARM_SAND};">Corpus Provenance:</strong>
            Repository records span <strong>{data['total_csv_runs']:,}</strong> structured NS-3 suite runs across 4 CSV datasets
            (<code>{data['fc_count']}</code> Final Comparison + <code>{data['gen_count']}</code> Generalisation + <code>{data['cl_count']}</code> Continuous vs. Frozen + <code>{data['ms_count']}</code> Multi-Seed),
            of which <strong>{data['total_continuous_runs']:,}</strong> executed active Continuous Q-Learning (<strong>{data['total_q_updates']:,}</strong> Q-updates recorded),
            alongside dedicated pretraining run <code>pretrain_dense.log</code> and <strong>{data['cl_progress_rows']:,}</strong> step-level Bellman transition rows. All counts below reflect genuine disk files only.
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("##### Dataset Breakdown on Disk")
    st.dataframe(_arrow_safe_df(data["corpus_df"]), use_container_width=True, hide_index=True)

    # 2. Training Configuration & RL Hyperparameters
    st.markdown("---")
    st.markdown("##### Training Configuration & RL Hyperparameters")
    pre_cfg = data.get("pretrain_cfg") or {}
    q_init = pre_cfg.get("q_init") or {}
    sim_mode = pre_cfg.get("sim_mode") or {}

    c_hp1, c_hp2, c_hp3, c_hp4, c_hp5, c_hp6 = st.columns(6)
    with c_hp1:
        st.metric("Learning Rate (Alpha)", str(q_init.get("Alpha", "Unavailable")))
    with c_hp2:
        st.metric("Discount Factor (Gamma)", str(q_init.get("Gamma", "Unavailable")))
    with c_hp3:
        st.metric("Exploration (Epsilon)", str(q_init.get("Epsilon", "Unavailable")))
    with c_hp4:
        st.metric("State Spaces", "8-State / 16-State")
    with c_hp5:
        st.metric("Candidate Table Size", f"{q_init.get('CandStateCount', '24')} slots")
    with c_hp6:
        st.metric("Initial Q-Value", str(q_init.get("InitialQVal", "0.0")))

    with st.expander("Pretraining Log Metadata & Evaluation Matrix Scope", expanded=False):
        if pre_cfg.get("available"):
            init_nodes = pre_cfg.get("init_nodes") or []
            st.markdown(
                f"**Source Log:** `results_p10_recovery/generalisation/pretrain_dense.log` "
                f"({pre_cfg.get('line_count', 0):,} lines) &bull; "
                f"**Scenario:** `{sim_mode.get('Scenario', '-')}` &bull; "
                f"**Mode:** `ContinuousLearning={sim_mode.get('ContinuousLearning', '-')}` &bull; "
                f"**Range:** `{sim_mode.get('Range', '-')} m` &bull; "
                f"**Initialized Nodes:** `{len(init_nodes)}`"
            )
            if init_nodes:
                st.dataframe(_arrow_safe_df(pd.DataFrame(init_nodes)), use_container_width=True, hide_index=True)
        fc_runs = data.get("fc_runs", pd.DataFrame())
        if not fc_runs.empty and "Config_ID" in fc_runs.columns and "Config_Name" in fc_runs.columns:
            cfg_df = (
                fc_runs[["Config_ID", "Config_Name"]]
                .drop_duplicates()
                .sort_values("Config_ID")
                .reset_index(drop=True)
            )
            st.markdown("**Final Comparison Configurations (160 runs each across 4 topologies × 4 conditions × 10 seeds):**")
            st.dataframe(_arrow_safe_df(cfg_df), use_container_width=True, hide_index=True)

    # 3. Training Performance Metrics & Aggregate Summaries
    st.markdown("---")
    st.markdown("##### Training Performance Metrics & Aggregate Summaries")
    perf_choice = st.selectbox(
        "Select Genuine Summary Dataset",
        [
            "Final Comparison Summary (Configs A-D, 68 rows)",
            "Generalisation Summary (CONTINUOUS vs FROZEN, 48 rows)",
            "Unseen Topology Generalisation (6 rows)",
            "Continuous vs. Frozen Scenario Summary (8 rows)",
            "Multi-Seed Robustness Summary (12 rows)",
            "Algorithm Audit Verification & State Coverage",
        ],
        key="train_hist_summary_select",
    )

    if perf_choice.startswith("Final Comparison Summary"):
        fc_runs = data["fc_runs"]
        if not fc_runs.empty and "Config_ID" in fc_runs.columns:
            agg_fc = (
                fc_runs.groupby(["Config_ID", "Config_Name"], dropna=False)
                .agg(
                    Runs=("Seed", "count"),
                    Mean_PDR_Pct=("PDR_Pct", "mean"),
                    Mean_Recovery_Success_Pct=("Recovery_Success_Rate", "mean"),
                    Mean_Recovery_Delay_s=("Recovery_Delay_s", "mean"),
                    Mean_E2E_Delay_s=("Mean_E2E_Delay_s", "mean"),
                    Mean_Energy_J=("Total_Energy_J", "mean"),
                    Total_Q_Updates=("Q_Updates_Total", "sum"),
                )
                .reset_index()
            )
            for col in ("Mean_PDR_Pct", "Mean_Recovery_Success_Pct", "Mean_Recovery_Delay_s", "Mean_E2E_Delay_s", "Mean_Energy_J"):
                agg_fc[col] = agg_fc[col].round(3)
            st.dataframe(_arrow_safe_df(agg_fc), use_container_width=True, hide_index=True)

        fc_sum = data["fc_summary"]
        if not fc_sum.empty:
            cols = [c for c in [
                "Level", "Config_ID", "Config_Name", "Topology", "Condition", "Sample_Size",
                "PDR_Pct_Mean", "PreFail_PDR_Pct_Mean", "PostFail_PDR_Pct_Mean",
                "Recovery_Success_Rate_Mean", "Recovery_Delay_s_Mean", "Mean_E2E_Delay_s_Mean",
                "Total_Energy_J_Mean", "Q_Updates_Total_Mean",
            ] if c in fc_sum.columns]
            st.caption(f"Full `final_comparison_summary.csv` ({len(fc_sum)} rows):")
            st.dataframe(_arrow_safe_df(fc_sum[cols]), use_container_width=True, hide_index=True)

    elif perf_choice.startswith("Generalisation Summary"):
        gen_sum = data["gen_summary"]
        if not gen_sum.empty:
            cols = [c for c in [
                "topology", "condition", "mode", "pdr_mean", "pdr_std", "pdr_count",
                "tx_packets_mean", "rx_packets_mean", "total_energy_j_mean",
                "cum_reward_mean", "q_updates_mean", "recovery_time_s_mean",
            ] if c in gen_sum.columns]
            st.caption(f"`generalisation_summary.csv` ({len(gen_sum)} rows):")
            st.dataframe(_arrow_safe_df(gen_sum[cols]), use_container_width=True, hide_index=True)
        else:
            st.info("`generalisation_summary.csv` is not present.")

    elif perf_choice.startswith("Unseen Topology Generalisation"):
        gen_unseen = data["gen_unseen"]
        if not gen_unseen.empty:
            st.caption(f"`unseen_topology_results.csv` ({len(gen_unseen)} rows):")
            st.dataframe(_arrow_safe_df(gen_unseen), use_container_width=True, hide_index=True)
        else:
            st.info("`unseen_topology_results.csv` is not present.")

    elif perf_choice.startswith("Continuous vs. Frozen Scenario Summary"):
        cl_sum = data["cl_summary"]
        if not cl_sum.empty:
            st.caption(f"`continuous_learning_summary.csv` ({len(cl_sum)} rows):")
            st.dataframe(_arrow_safe_df(cl_sum), use_container_width=True, hide_index=True)
        else:
            st.info("`continuous_learning_summary.csv` is not present.")

    elif perf_choice.startswith("Multi-Seed Robustness Summary"):
        ms_sum = data["ms_summary"]
        if not ms_sum.empty:
            cols = [c for c in [
                "condition_code", "condition", "scenario", "n_runs",
                "pdr_mean", "pdr_std", "pre_pdr_mean", "post_pdr_mean",
                "packets_recovered_mean", "first_post_rx_delay_mean",
                "energy_consumed_J_mean", "recovery_failures_mean", "alt_selections_mean",
            ] if c in ms_sum.columns]
            st.caption(f"`multiseed_summary_statistics.csv` ({len(ms_sum)} rows):")
            st.dataframe(_arrow_safe_df(ms_sum[cols]), use_container_width=True, hide_index=True)
        else:
            st.info("`multiseed_summary_statistics.csv` is not present.")

    else:
        audit_verif = data["audit_verif"]
        if not audit_verif.empty:
            st.caption("Algorithm Audit Training vs. Frozen Evaluation (`training_eval_verification.csv`):")
            st.dataframe(_arrow_safe_df(audit_verif), use_container_width=True, hide_index=True)
        fc_cov = data["fc_cov"]
        if not fc_cov.empty:
            st.caption(f"Final Comparison State Visitation Coverage (`state_action_coverage.csv`, {len(fc_cov)} rows):")
            st.dataframe(_arrow_safe_df(fc_cov), use_container_width=True, hide_index=True)
        gen_cov = data["gen_cov"]
        if not gen_cov.empty:
            st.caption(f"Generalisation State Visitation Coverage (`generalisation/state_action_coverage.csv`, {len(gen_cov)} rows):")
            st.dataframe(_arrow_safe_df(gen_cov), use_container_width=True, hide_index=True)

    # 4. Trained Q-Tables Generated Through Training
    st.markdown("---")
    st.markdown("##### Trained Q-Tables Generated Through Training")
    qtables = data.get("qtables") or []
    if not qtables:
        st.info("No saved training Q-table artifacts found.")
    else:
        qt_labels = [q["label"] for q in qtables]
        sel_qt_lbl = st.selectbox("Select Saved Q-Table Artifact", qt_labels, key="train_hist_qtable_select")
        sel_qt = next((q for q in qtables if q["label"] == sel_qt_lbl), qtables[0])

        qt1, qt2, qt3, qt4 = st.columns(4)
        with qt1:
            st.metric("Model Architecture", sel_qt["model_type"])
        with qt2:
            st.metric("State Rows", f"{sel_qt['state_count']} × 3 actions")
        with qt3:
            st.metric("Non-Zero State Q-Cells", str(sel_qt["non_zero_q_count"]))
        with qt4:
            st.metric("Non-Zero Candidate Slots", f"{sel_qt['non_zero_cand_count']} / {sel_qt['cand_count']}")

        st.caption(f"{sel_qt['description']} | SHA-256: `{sel_qt['sha256']}`")
        qc1, qc2 = st.columns([1.35, 1.0])
        with qc1:
            st.markdown("**State × Action Q-Table**")
            st.dataframe(_arrow_safe_df(sel_qt["q_df"]), use_container_width=True, hide_index=True)
        with qc2:
            st.markdown("**Non-Zero Learned Entries & Candidate Values**")
            if not sel_qt["non_zero_q_df"].empty:
                st.dataframe(_arrow_safe_df(sel_qt["non_zero_q_df"]), use_container_width=True, hide_index=True)
            if not sel_qt["non_zero_cand_df"].empty:
                st.markdown("**Non-Zero Candidate (`CAND`) Slots**")
                st.dataframe(_arrow_safe_df(sel_qt["non_zero_cand_df"]), use_container_width=True, hide_index=True)
            with st.expander("All 24 Candidate Slot Values", expanded=False):
                st.dataframe(_arrow_safe_df(sel_qt["cand_df"]), use_container_width=True, hide_index=True)

        audit_traj = data.get("audit_traj", pd.DataFrame())
        if not audit_traj.empty:
            with st.expander(f"Training Q-Value Convergence Trajectory ({len(audit_traj)} steps from algorithm_audit/q_value_trajectory.csv)", expanded=False):
                st.dataframe(_arrow_safe_df(audit_traj), use_container_width=True, hide_index=True)

    # 5. Browse Individual Training Records
    st.markdown("---")
    st.markdown("##### Browse Individual Training Records")
    browse_options = [
        f"Final Comparison Runs ({data['fc_count']} runs)",
        f"Generalisation Runs ({data['gen_count']} runs)",
        f"Continuous vs. Frozen Runs ({data['cl_count']} runs)",
        f"Multi-Seed Runs ({data['ms_count']} runs)",
        f"Step-by-Step Bellman Q-Learning Updates ({data['cl_progress_rows']:,} events)",
    ]
    browse_choice = st.selectbox("Select Dataset to Browse", browse_options, key="train_hist_browse_select")

    if browse_choice.startswith("Final Comparison"):
        df_src = data["fc_runs"]
        if not df_src.empty:
            fc_f1, fc_f2, fc_f3 = st.columns(3)
            with fc_f1:
                cfgs = ["All"] + sorted(df_src["Config_ID"].dropna().astype(str).unique().tolist())
                sel_cfg = st.selectbox("Config", cfgs, key="fc_browse_cfg")
            with fc_f2:
                topos = ["All"] + sorted(df_src["Topology"].dropna().astype(str).unique().tolist())
                sel_topo = st.selectbox("Topology", topos, key="fc_browse_topo")
            with fc_f3:
                conds = ["All"] + sorted(df_src["Condition"].dropna().astype(str).unique().tolist())
                sel_cond = st.selectbox("Condition", conds, key="fc_browse_cond")

            flt = df_src.copy()
            if sel_cfg != "All":
                flt = flt[flt["Config_ID"].astype(str) == sel_cfg]
            if sel_topo != "All":
                flt = flt[flt["Topology"].astype(str) == sel_topo]
            if sel_cond != "All":
                flt = flt[flt["Condition"].astype(str) == sel_cond]

            st.caption(f"Showing {len(flt):,} matching runs (up to 500 displayed).")
            st.dataframe(_arrow_safe_df(flt.head(500)), use_container_width=True, hide_index=True)

    elif browse_choice.startswith("Generalisation"):
        df_src = data["gen_runs"]
        if not df_src.empty:
            g_f1, g_f2, g_f3 = st.columns(3)
            with g_f1:
                modes = ["All"] + sorted(df_src["mode"].dropna().astype(str).unique().tolist())
                sel_mode = st.selectbox("Learning Mode", modes, key="gen_browse_mode")
            with g_f2:
                topos = ["All"] + sorted(df_src["topology"].dropna().astype(str).unique().tolist())
                sel_topo = st.selectbox("Topology", topos, key="gen_browse_topo")
            with g_f3:
                conds = ["All"] + sorted(df_src["condition"].dropna().astype(str).unique().tolist())
                sel_cond = st.selectbox("Condition", conds, key="gen_browse_cond")

            flt = df_src.copy()
            if sel_mode != "All":
                flt = flt[flt["mode"].astype(str) == sel_mode]
            if sel_topo != "All":
                flt = flt[flt["topology"].astype(str) == sel_topo]
            if sel_cond != "All":
                flt = flt[flt["condition"].astype(str) == sel_cond]

            st.caption(f"Showing {len(flt):,} matching runs.")
            st.dataframe(_arrow_safe_df(flt.head(500)), use_container_width=True, hide_index=True)

    elif browse_choice.startswith("Continuous vs. Frozen"):
        df_src = data["cl_runs"]
        if not df_src.empty:
            cl_f1, cl_f2 = st.columns(2)
            with cl_f1:
                modes = ["All"] + sorted(df_src["mode"].dropna().astype(str).unique().tolist())
                sel_mode = st.selectbox("Mode", modes, key="cl_browse_mode")
            with cl_f2:
                scens = ["All"] + sorted(df_src["scenario"].dropna().astype(str).unique().tolist())
                sel_scen = st.selectbox("Scenario", scens, key="cl_browse_scen")

            flt = df_src.copy()
            if sel_mode != "All":
                flt = flt[flt["mode"].astype(str) == sel_mode]
            if sel_scen != "All":
                flt = flt[flt["scenario"].astype(str) == sel_scen]

            st.caption(f"Showing {len(flt):,} matching runs.")
            st.dataframe(_arrow_safe_df(flt), use_container_width=True, hide_index=True)

    elif browse_choice.startswith("Multi-Seed"):
        df_src = data["ms_runs"]
        if not df_src.empty:
            m_f1, m_f2 = st.columns(2)
            with m_f1:
                codes = ["All"] + sorted(df_src["condition_code"].dropna().astype(str).unique().tolist())
                sel_code = st.selectbox("Condition Code", codes, key="ms_browse_code")
            with m_f2:
                scens = ["All"] + sorted(df_src["scenario"].dropna().astype(str).unique().tolist())
                sel_scen = st.selectbox("Scenario", scens, key="ms_browse_scen")

            flt = df_src.copy()
            if sel_code != "All":
                flt = flt[flt["condition_code"].astype(str) == sel_code]
            if sel_scen != "All":
                flt = flt[flt["scenario"].astype(str) == sel_scen]

            st.caption(f"Showing {len(flt):,} matching runs.")
            st.dataframe(_arrow_safe_df(flt), use_container_width=True, hide_index=True)

    else:
        df_src = data["cl_progress"]
        if not df_src.empty:
            p_f1, p_f2, p_f3 = st.columns(3)
            with p_f1:
                scens = ["All"] + sorted(df_src["scenario"].dropna().astype(str).unique().tolist())
                sel_scen = st.selectbox("Scenario", scens, key="prog_browse_scen")
            with p_f2:
                seeds = ["All"] + sorted(df_src["seed"].dropna().astype(str).unique().tolist(), key=lambda x: int(x) if x.isdigit() else 0)
                sel_seed = st.selectbox("Seed", seeds, key="prog_browse_seed")
            with p_f3:
                nodes = ["All"] + sorted(df_src["node"].dropna().astype(str).unique().tolist(), key=lambda x: int(x) if x.isdigit() else 0)
                sel_node = st.selectbox("Node", nodes, key="prog_browse_node")

            flt = df_src.copy()
            if sel_scen != "All":
                flt = flt[flt["scenario"].astype(str) == sel_scen]
            if sel_seed != "All":
                flt = flt[flt["seed"].astype(str) == sel_seed]
            if sel_node != "All":
                flt = flt[flt["node"].astype(str) == sel_node]

            st.caption(f"Showing first {min(len(flt), 500):,} of {len(flt):,} matching step-level Q-updates (`continuous_learning_corrected/q_learning_progress.csv`).")
            st.dataframe(_arrow_safe_df(flt.head(500)), use_container_width=True, hide_index=True)


def _render_simulation_history_tab(store_dir: str, saved_runs: List[Dict[str, Any]]) -> None:
    """Renders Tab 2: Persistent Simulation History list and modal Detailed Results Dialogue."""
    st.markdown(
        f"""
        <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; padding:14px 16px; border-radius:8px; margin-bottom:16px; display:flex; justify-content:space-between; align-items:center;">
            <div>
                <strong style="color:{COLOR_LIME_ACCENT}; font-size:1.05rem;">Saved Simulation History</strong>
                <div style="color:{COLOR_MUTED_TEXT}; font-size:0.83rem; margin-top:2px;">
                    Permanent, immutable records confirmed after simulation completion ({len(saved_runs)} saved).
                </div>
            </div>
            {render_badge("PERSISTENT HISTORY", badge_type="normal")}
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not saved_runs:
        st.markdown(
            f"""
            <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; padding:26px; border-radius:8px; text-align:center;">
                <div style="color:{COLOR_WARM_SAND}; font-weight:700; font-size:1.05rem;">No Saved Simulations Yet</div>
                <div style="color:{COLOR_MUTED_TEXT}; font-size:0.85rem; margin-top:6px;">
                    Run an NS-3 simulation on the <strong>Simulation</strong> page and click <strong>Yes — Save Simulation</strong> when prompted to store it here as Simulation #001.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        for rec in saved_runs:
            sim_id = str(rec.get("simulation_id"))
            serial_lbl = str(rec.get("serial_label") or f"Simulation #{int(rec.get('serial_number', 0)):03d}")
            ts_str = str(rec.get("sim_timestamp", "-")).replace("T", " ")
            n_count = rec.get("node_count", "-")
            src_id = rec.get("source_id")
            snk_id = rec.get("sink_id")
            route_endpoints = f"Node {src_id} → Node {snk_id}" if (src_id is not None and snk_id is not None) else "Not recorded"
            pkt_cnt = rec.get("packet_count")
            pkt_disp = f"{pkt_cnt} pkts" if pkt_cnt is not None else "Not recorded"
            l_mode = str(rec.get("learning_mode", "-"))
            status_str = str(rec.get("status", "Completed"))

            c_info, c_btn = st.columns([4.2, 1.1])
            with c_info:
                st.markdown(
                    f"""
                    <div style="background-color:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; border-radius:8px; padding:10px 14px; margin-bottom:8px;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <div>
                                <strong style="color:{COLOR_LIME_ACCENT}; font-size:0.98rem;">{serial_lbl}</strong>
                                <span style="color:{COLOR_OFF_WHITE}; font-weight:600; font-size:0.86rem; margin-left:8px;">{rec.get('topology_name', '')}</span>
                                <span style="color:{COLOR_MUTED_TEXT}; font-size:0.80rem; margin-left:10px;">{ts_str}</span>
                            </div>
                            <div>{_status_badge_html(status_str)}</div>
                        </div>
                        <div style="color:{COLOR_MUTED_TEXT}; font-size:0.82rem; margin-top:6px;">
                            <strong style="color:{COLOR_OFF_WHITE};">Nodes:</strong> {n_count} &bull;
                            <strong style="color:{COLOR_OFF_WHITE};">Endpoints:</strong> {route_endpoints} &bull;
                            <strong style="color:{COLOR_OFF_WHITE};">Packets:</strong> {pkt_disp} &bull;
                            <strong style="color:{COLOR_OFF_WHITE};">Learning:</strong> {l_mode}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_btn:
                st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
                if st.button("Open Details", key=f"btn_open_sim_{sim_id}", use_container_width=True, type="primary"):
                    st.session_state["selected_saved_sim_id"] = sim_id
                    _open_simulation_details_dialog(sim_id, store_dir)


def render_tested_results_view():
    """Renders Section 4: Separated Training History and Persistent Simulation History."""
    render_header(
        "Tested Results: Training History & Simulation History",
        "Inspect archived P10 RL training datasets and user-saved NS-3 experiments separately."
    )

    store_dir = st.session_state.get("saved_sims_dir_override") or DEFAULT_SAVED_SIMS_DIR
    saved_runs = list_saved_simulations(store_dir=store_dir)

    tab_training, tab_sim_hist = st.tabs(["Training History", "Simulation History"])
    with tab_training:
        _render_training_history_tab()
    with tab_sim_hist:
        _render_simulation_history_tab(store_dir, saved_runs)

    # Navigation Footer
    st.markdown("---")
    f_c1, f_c2 = st.columns([1, 1])
    with f_c1:
        if st.button("<< Return to Simulation", key="btn_results_to_sim"):
            set_active_section("Simulation")
            st.rerun()
    with f_c2:
        if st.button("Return to Overview >>", use_container_width=True, key="btn_results_to_overview"):
            set_active_section("Overview")
            st.rerun()

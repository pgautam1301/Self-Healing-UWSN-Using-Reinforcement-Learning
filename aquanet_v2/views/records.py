"""
records.py - "Records" tab: the evidence of what the agent has done and learned.

Read-only. It answers the panel's questions "how much did you train?", "where is the trained agent?"
and "show me a run": totals of all saved runs, one row per trained agent, and a list of every run
(newest first) with the route, delivery, files, and optional Q-values / replay of the chosen run.
"""

import glob
import json
import os
from datetime import datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from theme import render_header
from utils.network_identity import display_name
from utils.rl_learning import AGENT_DIR
from utils.run_store import list_runs, load_run
from views.results_common import render_before_after, render_replay
from views.training import _episode_story, _route_cards, _network_picture

KIND_LABEL = {"training": "training", "simulation": "simulation", "comparison": "comparison",
              "evaluation": "test (untrained vs trained)"}


def _when(t: str) -> str:
    try:
        return datetime.strptime(t, "%Y-%m-%d %H:%M:%S").strftime("%d %b %H:%M")
    except Exception:
        return t or "—"


def _metric(col, label: str, value: str) -> None:
    col.markdown(
        f"<div style='background:#1E352C;border:1px solid #3B5A4B;border-radius:10px;padding:10px 14px;'>"
        f"<div style='font-size:0.8rem;color:#AAB9AA;'>{label}</div>"
        f"<div style='font-size:1.5rem;font-weight:700;color:#F1F0E8;'>{value}</div></div>",
        unsafe_allow_html=True)


def _agents() -> list:
    rows = []
    for meta_p in glob.glob(os.path.join(AGENT_DIR, "agent_*.json")):
        if not os.path.isfile(meta_p.replace(".json", ".txt")):
            continue
        try:
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue
        name = meta.get("network_name") or os.path.basename(meta_p)[6:-5]
        layout = (meta.get("signature") or {}).get("layout") or []
        rows.append({
            "Network": display_name(name, len(layout) or None),
            "Nodes": len(layout) or "—",
            "Episodes learned": int(meta.get("runs_trained", 0)),
            "Last trained": _when(meta.get("last_updated")),
            "Saved in": "trained_agent/" + os.path.basename(meta_p).replace(".json", ".txt"),
        })
    return sorted(rows, key=lambda r: -r["Episodes learned"])


def render_records_view() -> None:
    render_header(
        "Records",
        "Every simulation is saved: its NS-3 log, its results and the Q-tables before and after. "
        "This page is the agent's learning history (read-only).",
    )
    runs = list_runs()   # newest first
    if not runs:
        st.info("No runs saved yet. Run a simulation or a training first.")
        return

    # ---------------- totals ----------------
    kinds = {}
    for r in runs:
        kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
    sessions = {r["training_session"] for r in runs if r.get("training_session")}
    times = sorted(r.get("time") or "" for r in runs if r.get("time"))
    period = (f"{_when(times[0])[:6]} – {_when(times[-1])[:6]}" if times else "—")
    c1, c2, c3, c4 = st.columns(4)
    _metric(c1, "Simulations run", str(len(runs)))
    _metric(c2, "Training episodes", str(kinds.get("training", 0)))
    _metric(c3, "Training sessions", str(len(sessions)))
    _metric(c4, "Period", period)
    st.caption(" · ".join(f"{KIND_LABEL.get(k, k)}: {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))

    # ---------------- trained agents ----------------
    st.markdown("#### Trained agents (one per network)")
    agents = _agents()
    if agents:
        st.dataframe(pd.DataFrame(agents), use_container_width=True, hide_index=True)
    else:
        st.caption("No trained agent yet.")

    # ---------------- all runs ----------------
    st.markdown("#### All runs (newest first)")
    f1, f2 = st.columns(2)
    kind_opts = ["All kinds"] + [KIND_LABEL.get(k, k) for k in ("training", "simulation", "comparison", "evaluation")
                                 if k in kinds]
    pick_kind = f1.selectbox("Kind", kind_opts, key="rec_kind")
    nets = sorted({r.get("topology_name") for r in runs if r.get("topology_name")})
    net_label = {n: display_name(n) for n in nets}
    pick_net = f2.selectbox("Network", ["All networks"] + [net_label[n] for n in nets], key="rec_net")
    shown = [r for r in runs
             if (pick_kind == "All kinds" or KIND_LABEL.get(r.get("kind"), r.get("kind")) == pick_kind)
             and (pick_net == "All networks" or net_label.get(r.get("topology_name")) == pick_net)]
    table = pd.DataFrame([{
        "Run": r["run_id"],
        "Kind": KIND_LABEL.get(r.get("kind"), r.get("kind")),
        "Network": net_label.get(r.get("topology_name"), r.get("topology_name")),
        "When": _when(r.get("time")),
        "Failure": r.get("failure_text") or "—",
        "Delivered": f"{r.get('rx', 0)}/{r.get('tx', 0)}",
        "PDR (%)": r.get("pdr"),
        "Learned": "yes" if r.get("updated_agent") else "no",
    } for r in shown])
    st.caption(f"{len(shown)} run{'s' if len(shown) != 1 else ''}. Click a row to see that run below. "
               "\"Learned\" = the run updated the trained agent.")
    event = st.dataframe(table, use_container_width=True, hide_index=True, height=320,
                         on_select="rerun", selection_mode="single-row", key="rec_table")
    rows_sel = (event.selection.rows if event is not None and hasattr(event, "selection") else []) or []
    if not shown:
        return
    chosen = shown[rows_sel[0]] if rows_sel else shown[0]

    # ---------------- the chosen run ----------------
    full = load_run(chosen["run_id"])
    if not full:
        st.warning("This run's files are no longer on disk.")
        return
    st.markdown(f"#### {chosen['run_id']} — {KIND_LABEL.get(chosen.get('kind'), chosen.get('kind'))}, "
                f"{net_label.get(chosen.get('topology_name'), chosen.get('topology_name'))}")
    story = _episode_story(full)
    story["episode"] = chosen["run_id"]
    card = _route_cards([story])[0].replace(f"Ep {chosen['run_id']}", "Route")
    st.markdown(card, unsafe_allow_html=True)
    files = [f for f in ("simulation.log", "agent_before.txt", "agent_after.txt", "aquanet_run.json",
                         "trace_events.json") if os.path.isfile(os.path.join(full.get("run_dir", ""), f))]
    st.caption("Saved files: " + " · ".join(files) + f"  —  folder: {full.get('run_dir', '—')}")
    v1, v2, v3 = st.columns(3)
    show_pic = v1.toggle("Show on the network", key=f"rec_pic_{chosen['run_id']}")
    show_q = v2.toggle("Show Q-values before vs after", key=f"rec_q_{chosen['run_id']}")
    show_rep = v3.toggle("Show the replay", key=f"rec_rep_{chosen['run_id']}")
    if show_pic:
        components.html(_network_picture(story), height=410)
    if show_q:
        render_before_after(full, key=f"rec_ba_{chosen['run_id']}")
    if show_rep:
        render_replay(full, key=f"rec_rp_{chosen['run_id']}")

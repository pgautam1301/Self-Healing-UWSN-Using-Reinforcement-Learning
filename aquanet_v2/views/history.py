"""
history.py - "History" tab: every simulation, training episode and test that was run.
Pick any run to replay it (packets + live Q-tables) and see its before/after tables.
"""

import pandas as pd
import streamlit as st

from theme import render_header
from utils.run_store import list_runs, load_run
from views.results_common import render_replay, render_before_after

KIND_LABELS = {"simulation": "Simulation", "training": "Training episode", "evaluation": "Untrained vs trained test",
               "comparison": "Comparison run"}
ROUTING_LABELS = {"vbf": "Q-learning + rules", "dbr": "DBR", "eedbr": "EEDBR"}


def render_history_view() -> None:
    render_header("History", "All previous simulations. Open any run to replay it and see its Q-tables and results.")

    runs = list_runs()
    if not runs:
        st.info("No simulations yet. Run one in the **Simulation** or **Training** tab.")
        return

    f1, f2 = st.columns([1, 1])
    kinds = ["All"] + sorted({r["kind"] for r in runs})
    kind = f1.selectbox("Show", kinds, format_func=lambda k: "All runs" if k == "All" else KIND_LABELS.get(k, k))
    nets = ["All"] + sorted({r["topology_name"] for r in runs})
    net = f2.selectbox("Network", nets)
    shown = [r for r in runs if (kind == "All" or r["kind"] == kind) and (net == "All" or r["topology_name"] == net)]

    df = pd.DataFrame([{
        "Run": r["run_id"], "Time": r["time"], "Type": KIND_LABELS.get(r["kind"], r["kind"]),
        "Episode": r.get("episode") or "", "Network": r["topology_name"], "Failure": r["failure_text"],
        "Method": ROUTING_LABELS.get(r.get("routing", "vbf"), r.get("routing", "")) + (
            "" if r.get("routing", "vbf") != "vbf" else (" (trained)" if r["started_trained"] else " (untrained)")),
        "Learning": "on" if r["learn"] else "off",
        "Delivered": f"{r['rx']}/{r['tx']}", "PDR (%)": r["pdr"], "ACK timeouts": r["ack_timeouts"],
        "Recovery (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—", "Energy (J)": round(r["total_energy"] or 0, 1),
    } for r in shown])
    st.dataframe(df, use_container_width=True, hide_index=True, height=min(420, 40 + 35 * len(df)))

    if not shown:
        return
    ids = [r["run_id"] for r in shown]
    sel = st.selectbox("Open a run", ids, format_func=lambda i: next(
        f"{r['run_id']} — {KIND_LABELS.get(r['kind'], r['kind'])} — {r['topology_name']} — {r['time']}" for r in shown if r["run_id"] == i))
    rec = load_run(sel)
    if not rec:
        st.error("This run's files could not be found on disk.")
        return
    st.markdown(f"### Replay of {sel}")
    render_replay(rec, key=f"hist_{sel}")
    st.markdown(f"### Results of {sel} — before vs after")
    render_before_after(rec, key=f"hist_ba_{sel}")

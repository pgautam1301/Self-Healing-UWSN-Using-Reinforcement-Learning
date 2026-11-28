"""
results_common.py - Shared, plain-language result panels used by Simulation, Training and History.

  render_replay(record)        animated packet replay + live Q-table of every node
  render_before_after(record)  before vs after: metrics, routes, energy, Q-values
"""

from typing import Any, Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from components.sim_player import render_sim_player_html
from models.uwsn_graph import NetworkGraph
from theme import (
    COLOR_DARK_MOSS, COLOR_LIME_ACCENT, COLOR_WARM_SAND, COLOR_OFF_WHITE,
    COLOR_MUTED_TEXT, COLOR_FAILURE_RED,
)
from utils.rl_learning import before_after_rows, route_summary, EVENT_LABELS
from utils.run_store import load_events, q_dict

PLOT_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    font=dict(color=COLOR_OFF_WHITE, size=12),
    title_font=dict(color=COLOR_OFF_WHITE, size=15),
    xaxis_gridcolor="#2E4A3E", yaxis_gridcolor="#2E4A3E",
    margin=dict(l=50, r=20, t=60, b=70),
    legend=dict(orientation="h", y=1.12),
)


def explain_box(html: str) -> None:
    st.markdown(
        f"<div style='background:{COLOR_DARK_MOSS}; border-left:4px solid {COLOR_LIME_ACCENT}; "
        f"border-radius:6px; padding:10px 14px; margin:6px 0 12px 0; font-size:0.88rem; color:{COLOR_OFF_WHITE};'>{html}</div>",
        unsafe_allow_html=True,
    )


def _route_str(route: List[int]) -> str:
    return " → ".join(str(n) for n in route) if route else "—"


def render_replay(record: Dict[str, Any], key: str = "replay") -> None:
    """Packet animation with the live Q-table of every node underneath (both follow the same clock)."""
    events = record.get("events") or load_events(record)
    graph = NetworkGraph.from_dict(record["topology"])
    sim_len = 3.0 + record.get("packet_count", 50) * record.get("packet_interval", 1.0) + 10.0
    # Q panel height: one card per non-sink node, ~7 cards per row, one line per neighbour
    n_cards = max(1, sum(1 for n in graph.nodes.values() if n.role != "sink"))
    nb_counts = [len(v) for v in (record.get("q_after") or {}).values()] or [1]
    q_h = 60 + ((n_cards + 6) // 7) * (34 + 19 * max(1, max(nb_counts)))
    html = render_sim_player_html(
        graph.to_dict(),
        graph.compute_simulation_routing(),
        events=events,
        sim_duration=float(sim_len),
        auto_play=False,
        canvas_height=560,
        q_start=q_dict(record.get("q_before")),
        q_updates=record.get("q_updates", []),
        q_panel_height=q_h,
    )
    components.html(html, height=560 + q_h + 10, scrolling=False)
    st.caption(
        "This is a replay of the real NS-3 run (NS-3 finishes in a few seconds, so we replay its log step by step). "
        "Green flash = Q went up (good experience), red flash = Q went down (no reply / failure)."
    )


def render_metrics_row(record: Dict[str, Any]) -> None:
    c = st.columns(6)
    c[0].metric("Packets delivered", f"{record.get('rx', 0)} / {record.get('tx', 0)}")
    c[1].metric("Delivery ratio (PDR)", f"{record.get('pdr', 0):.1f}%")
    rt = record.get("recovery_time")
    c[2].metric("Recovery time", f"{rt:.2f} s" if rt is not None else ("—" if not record.get("failed_nodes") else "not needed"))
    c[3].metric("ACK timeouts", record.get("ack_timeouts", 0))
    te = record.get("total_energy")
    c[4].metric("Energy used", f"{te:.1f} J" if te is not None else "—")
    c[5].metric("Agent", "Trained" if record.get("started_trained") else "Untrained")


def render_before_after(record: Dict[str, Any], key: str = "ba") -> None:
    """The comparison the panel asks for: what changed because of this simulation."""
    st.markdown("#### Summary")
    render_metrics_row(record)

    # --- Routes ---
    sink_id = next((n["id"] for n in record["topology"]["nodes"] if n.get("role") == "sink"), None)
    routes = route_summary(
        record.get("selections", []), sink_id,
        record.get("failure_time") if record.get("failed_nodes") else None,
        record.get("failed_nodes"),
    )
    init_r = routes.get("before", [])
    alt_r = routes.get("after", [])
    if alt_r == init_r:
        alt_r = []
    fail_txt = record.get("failure_text", "No failure")
    st.markdown(
        f"""
        <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:10px; margin:8px 0 14px 0;">
          <div style="background:{COLOR_DARK_MOSS}; border-radius:8px; padding:10px 12px;">
            <div style="color:{COLOR_MUTED_TEXT}; font-size:0.78rem;">Route before failure</div>
            <div style="color:{COLOR_LIME_ACCENT}; font-weight:700;">{_route_str(init_r)}</div></div>
          <div style="background:{COLOR_DARK_MOSS}; border-radius:8px; padding:10px 12px;">
            <div style="color:{COLOR_MUTED_TEXT}; font-size:0.78rem;">Failure</div>
            <div style="color:{COLOR_FAILURE_RED if record.get('failed_nodes') else COLOR_OFF_WHITE}; font-weight:700;">{fail_txt}</div></div>
          <div style="background:{COLOR_DARK_MOSS}; border-radius:8px; padding:10px 12px;">
            <div style="color:{COLOR_MUTED_TEXT}; font-size:0.78rem;">New route after self-healing</div>
            <div style="color:{COLOR_WARM_SAND}; font-weight:700;">{_route_str(alt_r) if alt_r else ('same route (no reroute needed)' if init_r else '—')}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_q, tab_e, tab_steps, tab_dec = st.tabs([
        "Q-values: before vs after", "Energy: before vs after", "Every learning step", "Routing decisions",
    ])

    # --- Q before / after ---
    with tab_q:
        before = q_dict(record.get("q_before"))
        after = q_dict(record.get("q_after"))
        rows = before_after_rows(before, after, record.get("failed_nodes"))
        if not before:
            st.caption("This run started with an **untrained** agent, so every Q-value started at 0.")
        else:
            st.caption("This run started from the **trained agent** (Q-values learned in earlier runs).")
        if not record.get("learn", True):
            st.caption("Learning was **off** for this run (evaluation), so Q-values did not change.")
        if rows:
            df = pd.DataFrame(rows)

            def _color(v):
                return f"color: {COLOR_LIME_ACCENT}" if v > 0.5 else (f"color: {COLOR_FAILURE_RED}" if v < -0.5 else "")
            st.dataframe(df.style.map(_color, subset=["Change"]).format(
                {"Q before": "{:.2f}", "Q after": "{:.2f}", "Change": "{:+.2f}"}),
                use_container_width=True, hide_index=True)
            labels = [f"{r['Node']}→{r['Next hop']}" for r in rows]
            fig = go.Figure()
            fig.add_bar(name="Q before", x=labels, y=[r["Q before"] for r in rows], marker_color="#718B68")
            fig.add_bar(name="Q after", x=labels, y=[r["Q after"] for r in rows], marker_color=COLOR_LIME_ACCENT)
            fig.update_layout(barmode="group", title="Q(node → next hop) before and after this run", height=340, **PLOT_LAYOUT)
            st.plotly_chart(fig, use_container_width=True, theme=None, key=f"{key}_qbar")
        else:
            st.info("No Q-values were recorded for this run.")

    # --- Energy before / after ---
    with tab_e:
        energy = record.get("energy", {})
        if energy:
            erows = []
            for nid in sorted(energy, key=lambda x: int(x)):
                e = energy[nid]
                erows.append({
                    "Node": int(nid), "Role": e.get("role", ""),
                    "Energy before (J)": round(e["initial"], 2),
                    "Energy after (J)": round(e["remaining"], 2),
                    "Used (J)": round(e["consumed"], 2),
                    "Used (%)": round(100.0 * e["consumed"] / e["initial"], 1) if e["initial"] else 0.0,
                })
            st.dataframe(pd.DataFrame(erows), use_container_width=True, hide_index=True)
            fig = go.Figure()
            fig.add_bar(name="Before", x=[str(r["Node"]) for r in erows], y=[r["Energy before (J)"] for r in erows], marker_color="#718B68")
            fig.add_bar(name="After", x=[str(r["Node"]) for r in erows], y=[r["Energy after (J)"] for r in erows], marker_color=COLOR_WARM_SAND)
            fig.update_layout(barmode="group", title="Battery energy of each node (J)", height=320, **PLOT_LAYOUT)
            st.plotly_chart(fig, use_container_width=True, theme=None, key=f"{key}_ebar")
            st.caption("A failed node stops using energy when it dies. Relays on the active route use the most energy.")
        else:
            st.info("No energy report found in this run's log.")

    # --- Learning steps ---
    with tab_steps:
        ups = record.get("q_updates", [])
        if ups:
            st.caption(
                "Each row is one Q-learning update:  **new Q = old Q + 0.3 × (reward + 0.9 × best Q of the neighbour − old Q)**"
            )
            st.dataframe(pd.DataFrame([{
                "Time (s)": round(u["time"], 2), "Node": u["node"], "Next hop": u["neighbor"],
                "What happened": EVENT_LABELS.get(u["event"], u["event"]), "Reward": round(u["reward"], 2),
                "Neighbour's best Q": round(u["onward"], 2), "Old Q": round(u["old_q"], 2), "New Q": round(u["new_q"], 2),
            } for u in ups]), use_container_width=True, hide_index=True, height=360)
        else:
            st.info("No learning steps (learning was off for this run).")

    # --- Decisions ---
    with tab_dec:
        sels = record.get("selections", [])
        if sels:
            st.caption(
                "How each next hop was chosen:  **total score = 0.6 × rule score + 0.4 × learned Q score**. "
                "'Explored' = the agent tried a random neighbour (10% of the time, only while learning)."
            )
            st.dataframe(pd.DataFrame([{
                "Time (s)": round(s["time"], 2), "Node": s["node"], "Packet": s["packet"],
                "Chosen next hop": s["selected"],
                "Rule score": None if s.get("heuristic") is None else round(s["heuristic"], 3),
                "Learned Q": None if s.get("q") is None else round(s["q"], 2),
                "Total score": round(s["score"], 3),
                "Why": "Explored (random try)" if s.get("explored") else ("Recovery after failure" if s["mode"] == "RECOVERY" else "Best score"),
            } for s in sels]), use_container_width=True, hide_index=True, height=360)
        else:
            st.info("No routing decisions recorded.")

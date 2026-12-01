"""
results_common.py - Shared, plain-language result panels used by Simulation, Training and History.

  render_replay(record)        animated packet replay + live Q-table of every node
  render_before_after(record)  before vs after: metrics, routes, energy, Q-values
"""

import math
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
    graph.sync_links_with_range()
    graph.links = {k: l for k, l in graph.links.items() if l.status != "Too far"}  # replay shows real neighbours only
    sim_len = 3.0 + record.get("packet_count", 50) * record.get("packet_interval", 1.0) + 10.0
    # Q panel height: one card per non-sink node, ~7 cards per row, one line per neighbour
    n_cards = max(1, sum(1 for n in graph.nodes.values() if n.role != "sink"))
    nb_counts = [len(v) for v in (record.get("q_after") or {}).values()] or [1]
    q_h = 60 + ((n_cards + 6) // 7) * (34 + 19 * max(1, max(nb_counts)))
    q_h = min(q_h, 520)   # big networks: the panel scrolls inside instead of leaving a tall empty area
    # Highlight the routes the packets REALLY took in this run (not the Build Network estimate):
    # normal route = most common path before the failure, detour = most common path after it.
    sink_id = next((n.id for n in graph.nodes.values() if n.role == "sink"), None)
    real = route_summary(record.get("selections", []), sink_id,
                         record.get("failure_time") if record.get("failed_nodes") else None,
                         record.get("failed_nodes"))
    routing = graph.compute_simulation_routing()
    routing["primary_path"] = real.get("before") or []
    routing["recovery_path"] = real.get("after") if real.get("after") != real.get("before") else []
    html = render_sim_player_html(
        graph.to_dict(),
        routing,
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
    has_failure = bool(record.get("failed_nodes"))

    def _box(label, value, color):
        return (f"<div style='background:{COLOR_DARK_MOSS}; border-radius:8px; padding:10px 12px;'>"
                f"<div style='color:{COLOR_MUTED_TEXT}; font-size:0.78rem;'>{label}</div>"
                f"<div style='color:{color}; font-weight:700;'>{value}</div></div>")

    if has_failure:
        boxes = [
            _box("Route the packets took before the failure", _route_str(init_r), COLOR_LIME_ACCENT),
            _box("Failure", fail_txt, COLOR_FAILURE_RED),
            _box("Route the packets took after the failure (self-healing)",
                 _route_str(alt_r) if alt_r else ("the same route: the failed sensor was not on it" if init_r else "—"),
                 COLOR_WARM_SAND),
        ]
    else:
        boxes = [
            _box("Route most packets took", _route_str(init_r), COLOR_LIME_ACCENT),
            _box("Failure", "No failure set — nothing to heal", COLOR_OFF_WHITE),
        ]
    st.markdown(
        f"<div style='display:grid; grid-template-columns:repeat({len(boxes)},1fr); gap:10px; margin:8px 0 4px 0;'>"
        + "".join(boxes) + "</div>",
        unsafe_allow_html=True,
    )
    st.caption("Measured from this run: the path most packets actually travelled, hop by hop. It is not a prediction "
               "— each sensor chose its own next hop during the simulation.")

    # --- Main picture: what the agent learned in this run ---
    before = q_dict(record.get("q_before"))
    after = q_dict(record.get("q_after"))
    rows = before_after_rows(before, after, record.get("failed_nodes"))
    st.markdown("#### What the agent learned in this run")
    if not record.get("learn", True):
        st.caption("Learning was **off** for this run (test), so the Q-values did not change.")
    changed = [r for r in rows if abs(r["Q after"] - r["Q before"]) > 0.005]
    if rows and not changed:
        st.info("No Q-value changed in this run.")
    if changed:
        labels = [f"{r['Node']}→{r['Next hop']}" for r in changed]
        show_vals = len(changed) <= 30          # value labels only while they stay readable
        fig = go.Figure()
        before_vals = [r["Q before"] for r in changed]
        fig.add_bar(name="Q before", x=labels, y=before_vals, marker_color=COLOR_WARM_SAND,
                    text=[f"{v:.1f}" for v in before_vals] if show_vals else None, textposition="outside")
        fig.add_bar(name="Q after", x=labels, y=[r["Q after"] for r in changed], marker_color=COLOR_LIME_ACCENT,
                    text=[f"{r['Q after']:.1f}" for r in changed] if show_vals else None, textposition="outside")
        fig.update_layout(barmode="group",
                          title=f"Links whose Q-value changed in this run ({len(changed)} of {len(rows)}) — higher = better next hop",
                          height=360, **PLOT_LAYOUT)
        st.plotly_chart(fig, use_container_width=True, theme=None, key=f"{key}_qbar")
        failed = set(record.get("failed_nodes") or [])
        dropped = [f"{r['Node']}→{r['Next hop']}" for r in changed if r["Next hop"] in failed and r["Change"] < -0.5]
        text = "Started untrained, so every \"before\" value is 0. " if not before else "Started from the trained agent. "
        if dropped:
            text += f"The links to the failed sensor ({', '.join(dropped)}) went down: the agent learned to avoid it. "
        text += "Green bar higher than orange = the agent learned that next hop is good. "
        if len(changed) < len(rows):
            text += (f"The other {len(rows) - len(changed)} links did not change (never tried, or learning was off); "
                     "they are in the Q-value table under Show details.")
        st.caption(text)
    if not rows:
        st.info("No Q-values were recorded for this run.")

    details = st.expander("Show details (tables, energy, every learning step, every routing decision)", expanded=False)
    tab_q, tab_e, tab_steps, tab_dec = details.tabs([
        "Q-value table", "Energy: before vs after", "Every learning step", "Routing decisions",
    ])

    # --- Q before / after ---
    with tab_q:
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
            # One battery bar per sensor: green = energy left, orange = energy used in this run.
            # The whole bar is the battery at the start, so the orange part is "before minus after".
            failed = set(record.get("failed_nodes") or [])
            erows_sorted = sorted(erows, key=lambda r: r["Used (J)"])
            names = [f"Node {r['Node']}" + (" (failed)" if r["Node"] in failed else "") for r in erows_sorted]
            fig = go.Figure()
            fig.add_bar(name="Energy left", y=names, x=[r["Energy after (J)"] for r in erows_sorted], orientation="h",
                        marker_color=COLOR_LIME_ACCENT, text=[f"{r['Energy after (J)']:.1f} J left" for r in erows_sorted],
                        textposition="inside", insidetextanchor="start", textfont=dict(color="#172923"))
            fig.add_bar(name="Energy used", y=names, x=[r["Used (J)"] for r in erows_sorted], orientation="h",
                        marker_color=COLOR_WARM_SAND, text=[f"{r['Used (J)']:.1f} J used" for r in erows_sorted],
                        textposition="outside", textfont=dict(color=COLOR_OFF_WHITE))
            max_init = max(r["Energy before (J)"] for r in erows_sorted)
            fig.update_layout(barmode="stack", title="Battery of each sensor after the run (full bar = battery at the start)",
                              height=110 + 42 * len(erows_sorted), xaxis=dict(title="Energy (J)", range=[0, max_init * 1.25]),
                              **{**PLOT_LAYOUT, "margin": dict(l=130, r=20, t=70, b=50)})
            st.plotly_chart(fig, use_container_width=True, theme=None, key=f"{key}_ebar")
            st.caption(
                "How to read it: each bar is one sensor's battery. Green = energy still left, orange = energy used in this run. "
                "Sending costs the most (2 W), but listening also costs energy (0.75 W), so a sensor uses energy even when it only "
                "hears packets meant for others. A failed sensor stops using energy when it dies, so its orange part is small."
            )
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
            explain_box(
                "<strong>How each next hop is chosen</strong> (each sensor scores every neighbour it can hear; the highest total wins):<br>"
                "&nbsp;&nbsp;<code>Total score = 0.6 × Rule score + 0.4 × Q-part</code><br>"
                "&nbsp;&nbsp;<code>Q-part = (tanh(Q ÷ 30) + 1) ÷ 2</code> &nbsp;— turns the learned Q into a number from 0 to 1: "
                "Q = 0 → 0.5 (no experience yet), Q = +30 → 0.88 (good), Q = −20 → 0.21 (bad).<br>"
                "&nbsp;&nbsp;If the next hop is the <b>sink itself</b>, Q-part = <b>1.0</b> (delivering straight to the sink is always best).<br>"
                "&nbsp;&nbsp;Rule score = 25% progress to sink + 25% battery + 25% link quality + 10% distance + 15% direction.<br>"
                "Example: Rule 0.836, Q 0 → 0.6 × 0.836 + 0.4 × 0.5 = <b>0.702</b>. "
                "'Explored' = a random try (10% of decisions, only while learning), so it may not be the highest score."
            )
            sink_id = next((n["id"] for n in record["topology"]["nodes"] if n.get("role") == "sink"), None)

            def _qpart(s):
                if s["selected"] == sink_id:
                    return 1.0
                if s.get("q") is None:
                    return None
                return round((math.tanh(s["q"] / 30.0) + 1.0) / 2.0, 3)

            st.dataframe(pd.DataFrame([{
                "Time (s)": round(s["time"], 2), "Node": s["node"], "Packet": s["packet"],
                "Chosen next hop": s["selected"],
                "Rule score": None if s.get("heuristic") is None else round(s["heuristic"], 3),
                "Learned Q": None if s.get("q") is None else round(s["q"], 2),
                "Q-part (0–1)": _qpart(s),
                "Total score": round(s["score"], 3),
                "Why": "Explored (random try)" if s.get("explored") else ("Recovery after failure" if s["mode"] == "RECOVERY" else "Best score"),
            } for s in sels]), use_container_width=True, hide_index=True, height=360)
        else:
            st.info("No routing decisions recorded.")

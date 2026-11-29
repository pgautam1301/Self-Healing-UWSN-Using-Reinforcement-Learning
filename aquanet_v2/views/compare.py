"""
compare.py - "Compare" tab: our Q-learning agent vs other routing approaches,
run live in NS-3 on the SAME network, SAME failure and SAME random seeds.

Agents (all real NS-3 runs):
  * Q-learning + rules, trained (ours)      - starts from the trained agent, learning off
  * Q-learning + rules, learning from zero  - starts untrained, learns during the run
  * Rules only                              - same rules, no learned Q-values
  * DBR    - Depth-Based Routing (Yan et al., 2008)
  * EEDBR  - Energy-Efficient DBR (Wahid et al., 2011)
"""

from datetime import datetime
from typing import Any, Dict, List

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from models.uwsn_graph import NetworkGraph, get_template_topology
from theme import (
    render_header, render_alert, COLOR_LIME, COLOR_SAND, COLOR_RED, COLOR_OFF_WHITE,
    COLOR_MUTED_TEXT, COLOR_BORDER, COLOR_PANEL_ALT,
)
from utils.rl_learning import agent_info
from utils.run_store import run_with_agent, list_runs, load_run, failure_summary
from views.results_common import explain_box, PLOT_LAYOUT

AGENTS = {
    "rl_trained": {
        "label": "Q-learning + rules — trained (ours)", "short": "Ours (trained)", "color": COLOR_LIME,
        "kw": dict(routing="vbf", self_healing=True, use_trained_agent=True, learn=False),
        "how": "Rules + Q-values learned in the Training tab.",
    },
    "rl_scratch": {
        "label": "Q-learning + rules — learning from zero", "short": "Ours (untrained)", "color": "#8FBF9F",
        "kw": dict(routing="vbf", self_healing=True, use_trained_agent=False, learn=True, update_agent=False),
        "how": "Same method, but starts with all Q = 0 and learns during this run.",
    },
    "rules": {
        "label": "Rules only (no learning)", "short": "Rules only", "color": COLOR_SAND,
        "kw": dict(routing="vbf", self_healing=True, use_trained_agent=False, learn=False),
        "how": "Same heuristic rules and failure detection, but no learned Q-values.",
    },
    "dbr": {
        "label": "DBR — Depth-Based Routing", "short": "DBR", "color": "#B39DDB",
        "kw": dict(routing="dbr", self_healing=False),
        "how": "Classic protocol: any shallower neighbour forwards after a waiting time.",
    },
    "eedbr": {
        "label": "EEDBR — Energy-Efficient DBR", "short": "EEDBR", "color": COLOR_RED,
        "kw": dict(routing="eedbr", self_healing=False),
        "how": "DBR that prefers neighbours with more battery, using periodic beacons.",
    },
}

APPROACHES = [
    ("Fixed route", "no", "no", "yes", "yes", "Keeps sending to the broken sensor; never learns."),
    ("Flooding", "yes", "no", "no", "yes", "Many duplicate copies drain batteries fast."),
    ("Rules only / DBR / EEDBR", "part", "no", "yes", "yes", "React only after packets are lost; same mistake every run."),
    ("Supervised ML", "part", "no", "part", "part", "Needs labelled failure data collected in advance."),
    ("Deep RL (DQN)", "yes", "yes", "no", "no", "Neural network is too heavy for a small sensor and hard to explain."),
    ("Q-learning + rules (ours)", "yes", "yes", "yes", "yes", "Small table, learns from replies, every value can be shown."),
]


def _mean(vals: List[float]):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _std(vals: List[float]):
    vals = [v for v in vals if v is not None]
    if len(vals) < 2:
        return 0.0
    m = sum(vals) / len(vals)
    return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5


def _bar(df: pd.DataFrame, col: str, title: str, yaxis: str, key: str, higher_better: bool):
    fig = go.Figure()
    fig.add_bar(
        x=df["Agent"], y=df[col], marker_color=df["Color"],
        error_y=dict(type="data", array=df.get(col + " sd", [0] * len(df)), visible=True, color=COLOR_MUTED_TEXT),
        text=[f"{v:.1f}" if v is not None else "—" for v in df[col]], textposition="outside",
    )
    fig.update_layout(title=f"{title}  ({'higher' if higher_better else 'lower'} is better)", height=330,
                      yaxis=dict(title=yaxis), showlegend=False, **PLOT_LAYOUT)
    st.plotly_chart(fig, use_container_width=True, theme=None, key=key)


def _delivery_race(runs: Dict[str, Dict[str, Any]], fail_time, key: str):
    """Animated 'race': packets delivered to the sink over simulation time, one line per agent."""
    t_end = max((max(r.get("delivery_times") or [0]) for r in runs.values()), default=10) + 2
    steps = [round(i * 1.0, 1) for i in range(0, int(t_end) + 2)]

    def counts_until(times, t):
        return sum(1 for x in times if x <= t)

    fig = go.Figure()
    for a, r in runs.items():
        times = r.get("delivery_times") or []
        fig.add_scatter(x=steps, y=[counts_until(times, t) for t in steps], mode="lines",
                        name=AGENTS[a]["short"], line=dict(color=AGENTS[a]["color"], width=3))
    frames = []
    for i in range(2, len(steps) + 1, 2):
        xs = steps[:i]
        frames.append(go.Frame(data=[
            go.Scatter(x=xs, y=[counts_until(r.get("delivery_times") or [], t) for t in xs])
            for r in runs.values()
        ], name=str(i)))
    fig.frames = frames
    if fail_time is not None:
        fig.add_vline(x=fail_time, line=dict(color=COLOR_RED, dash="dash"),
                      annotation_text="sensor fails", annotation_font_color=COLOR_RED)
    fig.update_layout(
        title="Packets delivered to the sink over time (press ▶ Play below to watch the race)", height=460,
        xaxis=dict(title="Simulation time (s)", range=[0, t_end]),
        yaxis=dict(title="Packets delivered (total)", range=[0, max(1, max(len(r.get('delivery_times') or []) for r in runs.values())) * 1.08]),
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=-0.2, xanchor="left", yanchor="top", showactive=False, buttons=[
            dict(label="▶ Play", method="animate",
                 args=[None, dict(frame=dict(duration=120, redraw=True), fromcurrent=True, transition=dict(duration=0))]),
            dict(label="⏸ Pause", method="animate",
                 args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")]),
        ])],
        **PLOT_LAYOUT,
    )
    st.plotly_chart(fig, use_container_width=True, theme=None, key=key)


def _concept_table_html() -> str:
    marks = {"yes": "✅", "part": "⚠️", "no": "❌"}
    head = ["Approach", "Handles a broken sensor?", "Learns?", "Fits a small sensor?", "Easy to explain?", "In short"]
    ths = "".join(f"<th style='text-align:left; padding:7px 9px; color:{COLOR_MUTED_TEXT}; font-size:0.8rem; "
                  f"border-bottom:1px solid {COLOR_BORDER};'>{h}</th>" for h in head)
    rows = ""
    for name, a, b, c, d, note in APPROACHES:
        ours = "ours" in name
        style = f"background:rgba(197,216,109,0.10); outline:2px solid {COLOR_LIME};" if ours else ""
        cells = [f"<b style='color:{COLOR_LIME if ours else COLOR_OFF_WHITE};'>{name}</b>"] + [marks[x] for x in (a, b, c, d)] + \
                [f"<span style='color:{COLOR_MUTED_TEXT}; font-size:0.82rem;'>{note}</span>"]
        rows += f"<tr style='{style}'>" + "".join(
            f"<td style='padding:7px 9px; border-bottom:1px solid {COLOR_BORDER};'>{c}</td>" for c in cells) + "</tr>"
    return f"<table style='width:100%; border-collapse:collapse;'><thead><tr>{ths}</tr></thead><tbody>{rows}</tbody></table>"


def render_compare_view() -> None:
    render_header(
        "Compare Agents",
        "Run our Q-learning agent and other routing methods on the same network and the same failure, then compare the real results.",
    )
    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")
    graph: NetworkGraph = st.session_state.network_graph

    explain_box(
        "<strong>Fair test:</strong> every agent runs in the real NS-3 simulator on <b>the same network</b>, "
        "with <b>the same sensor failure</b> and <b>the same random seeds</b>. Only the way of choosing the next hop changes. "
        "Each agent is run several times (different seeds) and the average is shown."
    )

    agent = agent_info(graph.name)
    c1, c2 = st.columns(2)
    c1.metric("Network", f"{graph.name} ({len(graph.nodes)} nodes)")
    c2.metric("Failure", failure_summary(graph))
    st.caption("The network and the failure are the ones set in **Build Network** — change them there to compare "
               "on a different setup.")
    if not graph.failure_config.failed_nodes:
        st.warning("No failure is set. Set a sensor to fail in **Build Network → Fault Injection** to test self-healing.")
    if not agent["exists"]:
        st.info("The trained agent does not exist yet — train it first in the **Training** tab, "
                "otherwise 'Ours (trained)' starts with all Q = 0.")

    with st.form("compare_form"):
        st.markdown("**Choose the agents to compare**")
        cols = st.columns(len(AGENTS))
        chosen = []
        for i, (a, info) in enumerate(AGENTS.items()):
            with cols[i]:
                if st.checkbox(info["short"], value=(a in ("rl_trained", "rules", "dbr")), key=f"cmp_{a}", help=info["how"]):
                    chosen.append(a)
        f1, f2 = st.columns(2)
        packets = f1.slider("Packets per run", 20, 100, 50, step=10)
        seeds = f2.slider("Runs per agent", 1, 5, 3,
                          help="How many times each agent is run. Each run uses a different random seed "
                               "(slightly different sound timing and losses), and the results are averaged, "
                               "so one lucky or unlucky run does not decide the winner. All agents get the "
                               "same seeds, so the test stays fair.")
        go_btn = st.form_submit_button("⚖️ Run comparison", type="primary", use_container_width=True)

    if go_btn and chosen:
        cmp_id = "cmp_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        total = len(chosen) * seeds
        bar = st.progress(0.0, text="Starting...")
        done, errors = 0, []
        for s in range(1, seeds + 1):
            for a in chosen:
                bar.progress(done / total, text=f"Running {AGENTS[a]['short']} (run {s}/{seeds}) in NS-3...")
                rec = run_with_agent(graph, packet_count=packets, seed=200 + s, kind="comparison",
                                     agent_label=a, comparison_id=cmp_id, **AGENTS[a]["kw"])
                if not rec.get("success"):
                    errors.append(f"{AGENTS[a]['short']}: {rec.get('message')}")
                done += 1
        bar.progress(1.0, text="Comparison finished.")
        st.session_state.compare_selected = cmp_id
        if errors:
            render_alert("Some runs failed: " + "; ".join(errors), alert_type="error")

    # ---------------- Results ----------------
    all_cmp = [r for r in list_runs("comparison") if r.get("comparison_id")]
    ids = []
    for r in all_cmp:
        if r["comparison_id"] not in ids:
            ids.append(r["comparison_id"])
    if not ids:
        st.info("No comparison yet. Choose agents above and click **Run comparison**.")
    else:
        sel_default = st.session_state.get("compare_selected")
        sel = st.selectbox(
            "Comparison to show", ids, index=ids.index(sel_default) if sel_default in ids else 0,
            format_func=lambda c: f"{c.replace('cmp_', '')} — {next(r['topology_name'] for r in all_cmp if r['comparison_id'] == c)}"
                                  f" — {next(r['failure_text'] for r in all_cmp if r['comparison_id'] == c)}",
        )
        runs = [r for r in all_cmp if r["comparison_id"] == sel]
        _render_results(runs)

    st.markdown("### Why Q-learning and not something else?")
    st.markdown(
        f"<div style='background:{COLOR_PANEL_ALT}; border-radius:10px; padding:10px 12px;'>{_concept_table_html()}</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Fixed routes, flooding, supervised ML and deep RL are compared by design (not run here). "
        "The agents above were run in NS-3 on your network."
    )


def _render_results(runs: List[Dict[str, Any]]) -> None:
    by_agent: Dict[str, List[Dict[str, Any]]] = {}
    for r in runs:
        by_agent.setdefault(r["agent_label"], []).append(r)
    order = [a for a in AGENTS if a in by_agent]

    rows = []
    for a in order:
        rs = by_agent[a]
        rows.append({
            "Agent": AGENTS[a]["short"], "Color": AGENTS[a]["color"], "key": a, "Runs": len(rs),
            "PDR (%)": _mean([r["pdr"] for r in rs]), "PDR (%) sd": _std([r["pdr"] for r in rs]),
            "Lost packets": _mean([r["tx"] - r["rx"] for r in rs]), "Lost packets sd": _std([r["tx"] - r["rx"] for r in rs]),
            "Energy (J)": _mean([r["total_energy"] for r in rs]), "Energy (J) sd": _std([r["total_energy"] for r in rs]),
            "Delay (s)": _mean([r.get("avg_delay") for r in rs]), "Delay (s) sd": _std([r.get("avg_delay") for r in rs]),
            "Duplicate copies": _mean([r.get("duplicates", 0) for r in rs]),
            "Energy per packet (J)": _mean([(r["total_energy"] / r["rx"]) if r["rx"] else None for r in rs]),
        })
    df = pd.DataFrame(rows)
    full0 = load_run(runs[0]["run_id"]) or {}
    fail_time = full0.get("failure_time") if full0.get("failed_nodes") else None

    # Verdict in plain words (computed from the data, never hard-coded)
    st.markdown("### Result")
    best = {
        "PDR (%)": (df.loc[df["PDR (%)"].idxmax(), "Agent"], True),
        "Lost packets": (df.loc[df["Lost packets"].idxmin(), "Agent"], False),
        "Energy (J)": (df.loc[df["Energy (J)"].idxmin(), "Agent"], False),
    }
    if df["Delay (s)"].notna().any():
        best["Delay (s)"] = (df.loc[df["Delay (s)"].idxmin(), "Agent"], False)
    cards = "".join(
        f"<div style='background:{COLOR_PANEL_ALT}; border-radius:8px; padding:10px 12px;'>"
        f"<div style='color:{COLOR_MUTED_TEXT}; font-size:0.8rem;'>Best {m.replace(' (%)', '').replace(' (J)', '').replace(' (s)', '').lower()}</div>"
        f"<div style='color:{COLOR_LIME if 'Ours' in w else COLOR_OFF_WHITE}; font-weight:800; font-size:1.05rem;'>{w}</div></div>"
        for m, (w, _) in best.items()
    )
    st.markdown(f"<div style='display:grid; grid-template-columns:repeat({len(best)},1fr); gap:10px;'>{cards}</div>",
                unsafe_allow_html=True)

    if "rl_trained" in by_agent:
        ours = df[df["key"] == "rl_trained"].iloc[0]
        others = df[df["key"] != "rl_trained"]
        if len(others):
            b = others.loc[others["PDR (%)"].idxmax()]
            diff = ours["PDR (%)"] - b["PDR (%)"]
            if diff > 0:
                cmp_txt = f"{diff:.1f} percentage points <b>more</b> than"
            elif diff < 0:
                cmp_txt = f"{-diff:.1f} percentage points <b>less</b> than"
            else:
                cmp_txt = "the same as"
            text = (f"Our trained Q-learning agent delivered <b>{ours['PDR (%)']:.1f}%</b> of packets "
                    f"({ours['Lost packets']:.1f} lost on average) &mdash; {cmp_txt} the best other method, "
                    f"{b['Agent']} ({b['PDR (%)']:.1f}%). ")
            cheaper = others[others["Energy (J)"] < ours["Energy (J)"]]
            if len(cheaper):
                text += (f"{', '.join(cheaper['Agent'])} used less total energy, but energy only matters together "
                         f"with delivery: see <b>energy per delivered packet</b> in the table below.")
            explain_box(text)

    # Charts
    st.markdown("### Graphs")
    by_seed1 = {}
    for a in order:
        first = sorted(by_agent[a], key=lambda r: r.get("seed", 0))[0]
        full = load_run(first["run_id"])
        if full:
            by_seed1[a] = full
    if by_seed1:
        _delivery_race(by_seed1, fail_time, key="cmp_race")

    g1, g2 = st.columns(2)
    with g1:
        _bar(df, "PDR (%)", "Packets delivered (%)", "PDR (%)", "cmp_pdr", True)
    with g2:
        _bar(df, "Lost packets", "Packets lost", "Packets", "cmp_lost", False)
    g3, g4 = st.columns(2)
    with g3:
        _bar(df, "Energy (J)", "Total energy used", "Joules", "cmp_energy", False)
    with g4:
        if df["Delay (s)"].notna().any():
            _bar(df.fillna({"Delay (s)": 0}), "Delay (s)", "Average time to reach the sink", "Seconds", "cmp_delay", False)

    # Energy per node (first seed of each agent)
    if by_seed1:
        fig = go.Figure()
        for a, full in by_seed1.items():
            en = full.get("energy", {})
            nodes = sorted(en, key=lambda x: int(x))
            fig.add_bar(name=AGENTS[a]["short"], x=[str(n) for n in nodes], y=[en[n]["consumed"] for n in nodes],
                        marker_color=AGENTS[a]["color"])
        fig.update_layout(barmode="group", title="Energy used by each sensor (J)", height=340,
                          xaxis=dict(title="Sensor"), yaxis=dict(title="Joules"), **PLOT_LAYOUT)
        st.plotly_chart(fig, use_container_width=True, theme=None, key="cmp_node_energy")

    st.markdown("### Numbers")
    show = df[["Agent", "Runs", "PDR (%)", "Lost packets", "Energy (J)", "Energy per packet (J)", "Delay (s)", "Duplicate copies"]].copy()
    st.dataframe(show.style.format({
        "PDR (%)": "{:.1f}", "Lost packets": "{:.1f}", "Energy (J)": "{:.1f}", "Energy per packet (J)": "{:.2f}",
        "Delay (s)": lambda v: "—" if pd.isna(v) else f"{v:.2f}", "Duplicate copies": "{:.1f}",
    }), use_container_width=True, hide_index=True)
    st.markdown(
        "".join(f"<div style='font-size:0.85rem; color:{COLOR_MUTED_TEXT};'><b style='color:{AGENTS[a]['color']};'>"
                f"{AGENTS[a]['short']}</b>: {AGENTS[a]['how']}</div>" for a in order),
        unsafe_allow_html=True,
    )

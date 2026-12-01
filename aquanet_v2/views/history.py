"""
history.py - "History" tab: everything that already happened, in three sub-tabs.

  All runs           every simulation, training episode, test and comparison; open one for full details
  Trained agent      the agent now, and every earlier version (one per run that changed it)
  Learning progress  per training session: learning curves + every episode with all its data
"""

from datetime import datetime
from typing import Any, Dict, List

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from theme import render_header, COLOR_LIME_ACCENT, COLOR_FAILURE_RED
from utils.rl_learning import agent_info
from utils.run_store import list_runs, load_run, agent_versions, q_dict
from views.results_common import render_replay, render_before_after, PLOT_LAYOUT

KIND_LABELS = {"simulation": "Simulation", "training": "Training episode", "evaluation": "Untrained vs trained test",
               "comparison": "Comparison run"}
ROUTING_LABELS = {"vbf": "Q-learning + rules", "dbr": "DBR", "eedbr": "EEDBR"}
LINE_COLORS = ["#C5D86D", "#E5A875", "#D96C63", "#8FBF9F", "#F1F0E8", "#B39DDB", "#7FB3A8", "#E8C547"]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def training_sessions(network: str) -> List[str]:
    """Training session ids of a network, oldest first."""
    return sorted({r["training_session"] for r in list_runs("training")
                   if r.get("topology_name") == network and r.get("training_session")})


def session_label(s: str, sessions: List[str], runs: List[Dict[str, Any]]) -> str:
    """'Session 2 (latest) · 30 Nov, 00:23 · 3 episodes · Node 101 fails at 15s'"""
    rs = [r for r in runs if r.get("training_session") == s]
    try:
        when = datetime.strptime(s.replace("train_", ""), "%Y%m%d_%H%M%S").strftime("%d %b, %H:%M")
    except ValueError:
        when = s
    n = sessions.index(s) + 1 if s in sessions else "?"
    latest = " (latest)" if sessions and s == sessions[-1] else ""
    fail = rs[0].get("failure_text", "") if rs else ""
    return f"Session {n}{latest} · {when} · {len(rs)} episodes · {fail}"


def _network_picker(key: str, runs: List[Dict[str, Any]]) -> str:
    nets = sorted({r["topology_name"] for r in runs})
    current = st.session_state.network_graph.name if "network_graph" in st.session_state else None
    idx = nets.index(current) if current in nets else 0
    return st.selectbox("Network", nets, index=idx, key=key)


# ---------------------------------------------------------------------------
# Sub-tab 1: All runs
# ---------------------------------------------------------------------------
def _render_all_runs(runs: List[Dict[str, Any]]) -> None:
    changed_ids = set()
    for net in {r["topology_name"] for r in runs}:
        changed_ids |= {v["run_id"] for v in agent_versions(net)}

    f1, f2, f3 = st.columns(3)
    kinds = ["All"] + sorted({r["kind"] for r in runs}) + ["changed"]
    kind = f1.selectbox("Show", kinds, key="hist_kind",
                        format_func=lambda k: {"All": "All runs", "changed": "Only runs that changed the agent"}.get(k, KIND_LABELS.get(k, k)))
    nets = ["All"] + sorted({r["topology_name"] for r in runs})
    net = f2.selectbox("Network", nets, key="hist_net")
    shown = [r for r in runs if (net == "All" or r["topology_name"] == net)]
    if kind == "changed":
        shown = [r for r in shown if r["run_id"] in changed_ids]
    elif kind != "All":
        shown = [r for r in shown if r["kind"] == kind]
    sess_all = sorted({r["training_session"] for r in shown if r.get("training_session")})
    sess = f3.selectbox("Training session", ["All"] + sess_all[::-1], key="hist_sess",
                        format_func=lambda s: "All" if s == "All" else session_label(
                            s, training_sessions(next(r["topology_name"] for r in shown if r.get("training_session") == s)), shown))
    if sess != "All":
        shown = [r for r in shown if r.get("training_session") == sess]

    df = pd.DataFrame([{
        "Run": r["run_id"], "Time": r["time"], "Type": KIND_LABELS.get(r["kind"], r["kind"]),
        "Episode": r.get("episode") or "", "Network": r["topology_name"], "Failure": r["failure_text"],
        "Method": ROUTING_LABELS.get(r.get("routing", "vbf"), r.get("routing", "")) + (
            "" if r.get("routing", "vbf") != "vbf" else (" (trained)" if r["started_trained"] else " (untrained)")),
        "Changed agent": "yes" if r["run_id"] in changed_ids else "no",
        "Delivered": f"{r['rx']}/{r['tx']}", "PDR (%)": r["pdr"], "ACK timeouts": r["ack_timeouts"],
        "Recovery (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—",
        "Energy (J)": round(r["total_energy"] or 0, 1),
    } for r in shown])
    if df.empty:
        st.info("No runs match these filters.")
        return
    st.dataframe(df, use_container_width=True, hide_index=True, height=min(420, 40 + 35 * len(df)))

    ids = [r["run_id"] for r in shown]
    sel = st.selectbox("Open a run", ids, key="hist_open", format_func=lambda i: next(
        f"{r['run_id']} — {KIND_LABELS.get(r['kind'], r['kind'])} — {r['topology_name']} — {r['time']}" for r in shown if r["run_id"] == i))
    rec = load_run(sel)
    if not rec:
        st.error("This run's files could not be found on disk.")
        return
    st.markdown(f"### Replay of {sel}")
    render_replay(rec, key=f"hist_{sel}")
    st.markdown(f"### Results of {sel} — before vs after")
    render_before_after(rec, key=f"hist_ba_{sel}")


# ---------------------------------------------------------------------------
# Sub-tab 2: Trained agent (latest + every version)
# ---------------------------------------------------------------------------
def _q_cards_html(q: Dict[int, Dict[int, float]], prev: Dict[int, Dict[int, float]], failed: set) -> str:
    """One card per sensor: Q(node → neighbour), ★ = current best, ▲/▼ = change since the previous version."""
    cards = ""
    for node in sorted(q):
        nbs = q[node]
        if not nbs:
            continue
        alive = {nb: v for nb, v in nbs.items() if nb not in failed}
        best = max(alive, key=alive.get) if alive else None
        rows = ""
        for nb in sorted(nbs):
            v = nbs[nb]
            pv = (prev or {}).get(node, {}).get(nb)
            if not prev:
                arrow = ""                      # nothing to compare with: show values only
            elif pv is None:
                arrow = "<span style='color:#AAB9AA;'>new</span>"
            elif v - pv > 0.05:
                arrow = f"<span style='color:{COLOR_LIME_ACCENT};'>▲ {v - pv:+.1f}</span>"
            elif v - pv < -0.05:
                arrow = f"<span style='color:{COLOR_FAILURE_RED};'>▼ {v - pv:+.1f}</span>"
            else:
                arrow = "<span style='color:#AAB9AA;'>=</span>"
            col = COLOR_LIME_ACCENT if v >= 0 else COLOR_FAILURE_RED
            star = " ★" if nb == best else ""
            tag = " (failed)" if nb in failed else ""
            rows += (f"<div style='display:flex; justify-content:space-between; gap:10px; font-size:0.82rem;'>"
                     f"<span style='color:{'#C5D86D' if star else '#AAB9AA'};'>→ {nb}{star}{tag}</span>"
                     f"<span><b style='color:{col};'>{v:.1f}</b> &nbsp;{arrow}</span></div>")
        cards += (f"<div style='background:#172923; border:1px solid #284438; border-radius:8px; padding:8px 10px; min-width:190px;'>"
                  f"<div style='color:#F1F0E8; font-weight:700; font-size:0.85rem; margin-bottom:4px;'>Node {node}</div>{rows}</div>")
    return f"<div style='display:flex; flex-wrap:wrap; gap:10px;'>{cards}</div>"


def _render_trained_agent(runs: List[Dict[str, Any]]) -> None:
    st.caption("The agent is the saved Q-table of every sensor. It changes every time a run learns from the trained agent "
               "(Training episodes, or a Simulation with learning on). Each such run makes a new version.")
    net = _network_picker("agent_net", runs)
    versions = agent_versions(net)
    agent = agent_info(net)
    if not agent["exists"] or not versions:
        st.info("This network has no trained agent yet. Train it in the **Training** tab.")
        return

    sessions = training_sessions(net)
    total = len(versions)

    def _label(i: int) -> str:
        r = versions[i - 1]
        src = (f"Training {session_label(r['training_session'], sessions, runs).split(' · ')[0]}, episode {r.get('episode')}"
               if r.get("kind") == "training" else "Simulation")
        return f"#{i}{' (latest)' if i == total else ''} · {r['run_id']} · {src} · {(r.get('time') or '')[5:16]} · delivered {r['rx']}/{r['tx']}"

    pick = st.selectbox("Agent version (newest first)", list(range(total, 0, -1)), format_func=_label,
                        key=f"agent_version_{net}_{total}")
    rec = load_run(versions[pick - 1]["run_id"])
    prev = load_run(versions[pick - 2]["run_id"]) if pick > 1 else None
    if not rec:
        st.error("This run's files could not be found on disk.")
        return

    c = st.columns(5)
    c[0].metric("Version", f"#{pick} of {total}")
    c[1].metric("Changed by", "Training" if rec.get("kind") == "training" else "Simulation")
    c[2].metric("Packets delivered", f"{rec['rx']} / {rec['tx']}")
    c[3].metric("ACK timeouts", rec.get("ack_timeouts", 0))
    rt = rec.get("recovery_time")
    c[4].metric("Recovery time", f"{rt:.2f} s" if rt is not None else "—")
    st.caption(f"{rec['run_id']} · {rec.get('time')} · {rec.get('failure_text', '')}. "
               + ("This is the current agent: the next run that starts from the trained agent uses it."
                  if pick == total else "Older version; the latest one is what the next run starts from."))
    st.markdown(f"**Q-table after {rec['run_id']}** — Q(node → next hop) · ★ = the node's best next hop now · "
                + (f"▲/▼ = change since version #{pick - 1}" if pick > 1 else "first version, so every value is new"))
    st.markdown(_q_cards_html(q_dict(rec.get("q_after")), q_dict(prev.get("q_after")) if prev else {},
                              set(rec.get("failed_nodes") or [])), unsafe_allow_html=True)
    st.caption("To replay this run with packets and live Q-tables, open it in **All runs**.")


# ---------------------------------------------------------------------------
# Sub-tab 3: Learning progress (per training session)
# ---------------------------------------------------------------------------
def _render_learning_progress(runs: List[Dict[str, Any]]) -> None:
    net = _network_picker("progress_net", runs)
    train_runs = [r for r in list_runs("training") if r.get("topology_name") == net]
    sessions = training_sessions(net)
    if not sessions:
        st.info("No training sessions for this network yet. Train it in the **Training** tab.")
        return
    newest_first = sessions[::-1]
    default = st.session_state.get("training_selected_session")
    sess = st.selectbox("Training session (each click on Train agent is one session)", newest_first,
                        index=newest_first.index(default) if default in newest_first else 0,
                        format_func=lambda s: session_label(s, sessions, train_runs), key=f"progress_sess_{net}")
    eps = sorted([r for r in train_runs if r.get("training_session") == sess], key=lambda r: r.get("episode") or 0)
    full = [f for f in (load_run(r["run_id"]) for r in eps) if f]

    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        fig.add_scatter(x=[r["episode"] for r in eps], y=[r["pdr"] for r in eps], mode="lines+markers", name="PDR (%)",
                        line=dict(color=COLOR_LIME_ACCENT, width=3))
        fig.add_bar(x=[r["episode"] for r in eps], y=[r["ack_timeouts"] for r in eps], name="ACK timeouts",
                    marker_color=COLOR_FAILURE_RED, opacity=0.55, yaxis="y2")
        fig.update_layout(title="Delivery and timeouts per episode", height=330, xaxis=dict(title="Episode", dtick=1),
                          yaxis=dict(title="PDR (%)"), yaxis2=dict(title="Timeouts", overlaying="y", side="right", showgrid=False),
                          **PLOT_LAYOUT)
        st.plotly_chart(fig, use_container_width=True, theme=None, key=f"prog_pdr_{sess}")
    with c2:
        nodes = sorted({int(n) for f in full for n, v in f.get("q_after", {}).items() if v})
        src = next((n["id"] for n in (full[0]["topology"]["nodes"] if full else []) if n.get("role") == "source"), None)
        node_sel = st.selectbox("Show Q-values of node", nodes, index=nodes.index(src) if src in nodes else 0,
                                key=f"prog_node_{sess}") if nodes else None
        if node_sel is not None:
            fig2 = go.Figure()
            nbs = sorted({int(nb) for f in full for nb in q_dict(f.get("q_after")).get(node_sel, {})})
            for i, nb in enumerate(nbs):
                fig2.add_scatter(x=[f["episode"] for f in full],
                                 y=[q_dict(f.get("q_after")).get(node_sel, {}).get(nb) for f in full],
                                 mode="lines+markers", name=f"Q({node_sel}→{nb})",
                                 line=dict(color=LINE_COLORS[i % len(LINE_COLORS)], width=3))
            fig2.update_layout(title=f"How Node {node_sel}'s Q-values changed", height=330,
                               xaxis=dict(title="Episode", dtick=1), yaxis=dict(title="Q-value (end of episode)"), **PLOT_LAYOUT)
            st.plotly_chart(fig2, use_container_width=True, theme=None, key=f"prog_q_{sess}")

    st.dataframe(pd.DataFrame([{
        "Episode": r["episode"], "Run": r["run_id"], "Delivered": f"{r['rx']}/{r['tx']}", "PDR (%)": r["pdr"],
        "ACK timeouts": r["ack_timeouts"],
        "Recovery (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—",
        "Energy used (J)": round(r["total_energy"] or 0, 2),
    } for r in eps]), use_container_width=True, hide_index=True)

    st.markdown("#### Episode details")
    ep_no = st.radio("Episode", [r["episode"] for r in eps], horizontal=True, key=f"prog_ep_{sess}",
                     format_func=lambda e: f"Episode {e}")
    rec = next((f for f in full if f.get("episode") == ep_no), None)
    if rec:
        st.caption(f"All data of episode {ep_no} ({rec['run_id']}). To replay it with packets, open {rec['run_id']} in **All runs**.")
        render_before_after(rec, key=f"prog_ba_{rec['run_id']}")


# ---------------------------------------------------------------------------
def render_history_view() -> None:
    render_header("History", "Everything that already happened: every run, the trained agent's versions, and the learning progress.")
    runs = list_runs()
    if not runs:
        st.info("No simulations yet. Run one in the **Simulation** or **Training** tab.")
        return
    t_all, t_agent, t_prog = st.tabs(["All runs", "Trained agent", "Learning progress"])
    with t_all:
        _render_all_runs(runs)
    with t_agent:
        _render_trained_agent(runs)
    with t_prog:
        _render_learning_progress(runs)

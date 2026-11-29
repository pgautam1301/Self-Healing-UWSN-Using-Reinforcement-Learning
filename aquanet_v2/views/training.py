"""
training.py - "Training" tab: the place where you DO things with the agent.

  1. Train the agent   run several simulations (episodes) in a row; each starts from what the
                       previous one learned. Afterwards a short result is shown.
  2. Test              untrained vs trained agent on the same failure and seed, learning off.

After training it shows the learning charts and what the agent knows now.
"""

import random
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from models.uwsn_graph import NetworkGraph, get_template_topology
from theme import render_header, render_alert, COLOR_LIME_ACCENT, COLOR_FAILURE_RED
from utils.rl_learning import agent_info, reset_agent, network_changes
from utils.run_store import run_with_agent, list_runs, load_run, failure_summary, q_dict
from views.results_common import explain_box, PLOT_LAYOUT
from views.history import _q_cards_html

LINE_COLORS = ["#C5D86D", "#E5A875", "#D96C63", "#8FBF9F", "#F1F0E8", "#B39DDB", "#7FB3A8", "#E8C547"]


def _learning_charts(session: str) -> None:
    """The two charts that prove learning, for one training session."""
    eps = sorted([r for r in list_runs("training") if r.get("training_session") == session],
                 key=lambda r: r.get("episode") or 0)
    full = [f for f in (load_run(r["run_id"]) for r in eps) if f]
    if not eps:
        return
    varied = len({r.get("failure_text") for r in eps}) > 1
    xs = [r["episode"] for r in eps]
    xaxis = dict(title="Episode", dtick=1)
    if varied:   # show which sensor failed under each episode number
        xaxis = dict(title="Episode (sensor that failed)", tickvals=xs,
                     ticktext=[f"{r['episode']}<br>✗{(r.get('failure_text') or '—').split(' fails')[0].replace('Node ', '')}"
                               for r in eps])
    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        fig.add_scatter(x=[r["episode"] for r in eps], y=[r["pdr"] for r in eps], mode="lines+markers",
                        name="Delivered (%)", line=dict(color=COLOR_LIME_ACCENT, width=3))
        fig.add_bar(x=[r["episode"] for r in eps], y=[r["ack_timeouts"] for r in eps], name="ACK timeouts",
                    marker_color=COLOR_FAILURE_RED, opacity=0.55, yaxis="y2")
        fig.update_layout(title="Delivery and timeouts per episode", height=320, xaxis=xaxis,
                          yaxis=dict(title="Delivered (%)"),
                          yaxis2=dict(title="Timeouts", overlaying="y", side="right", showgrid=False), **PLOT_LAYOUT)
        st.plotly_chart(fig, use_container_width=True, theme=None, key=f"tr_pdr_{session}")
    with c2:
        src = next((n["id"] for n in (full[0]["topology"]["nodes"] if full else []) if n.get("role") == "source"), None)
        if src is not None:
            fig2 = go.Figure()
            nbs = sorted({nb for f in full for nb in q_dict(f.get("q_after")).get(src, {})})
            for i, nb in enumerate(nbs):
                fig2.add_scatter(x=[f["episode"] for f in full],
                                 y=[q_dict(f.get("q_after")).get(src, {}).get(nb) for f in full],
                                 mode="lines+markers", name=f"Q({src}→{nb})",
                                 line=dict(color=LINE_COLORS[i % len(LINE_COLORS)], width=3))
            fig2.update_layout(title=f"What the source (Node {src}) learned about each neighbour", height=320,
                               xaxis=xaxis, yaxis=dict(title="Q-value (higher = better)"),
                               **PLOT_LAYOUT)
            st.plotly_chart(fig2, use_container_width=True, theme=None, key=f"tr_q_{session}")
    if varied:
        st.caption("A different sensor failed in each episode (✗ under the episode number). Left: delivery should "
                   "stay high and timeouts should drop as the agent learns more backups. Right: a neighbour's Q drops "
                   "in the episodes where it failed and recovers when it works again, so the agent learns which "
                   "neighbours are reliable overall.")
    else:
        st.caption("Left: delivery should stay high and timeouts should drop. Right: the failed neighbour's Q goes down "
                   "and the backup's Q goes up, so the source learns to prefer the backup.")


def _first_hop_choices(rec, before_fail: bool):
    src = None
    for n in rec["topology"]["nodes"]:
        if n.get("role") == "source":
            src = n["id"]
    t_fail = rec.get("failure_time", 1e9) if rec.get("failed_nodes") else 1e9
    counts = {}
    for s in rec.get("selections", []):
        if s["node"] == src and ((s["time"] < t_fail) == before_fail):
            counts[s["selected"]] = counts.get(s["selected"], 0) + 1
    return ", ".join(f"Node {k}: {v}×" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])) or "—"


def _failure_candidates(graph: NetworkGraph) -> list:
    """Sensors that may fail in a 'vary the failure' episode: not the source or sink, and the
    source can still reach the sink without them (otherwise there is nothing to learn)."""
    relays = sorted(nid for nid, n in graph.nodes.items() if n.role not in ("source", "sink"))
    srcs, snks = graph.get_source_nodes(), graph.get_sink_nodes()
    if not srcs or not snks:
        return relays
    g = NetworkGraph.from_dict(graph.to_dict())
    g.sync_links_with_range()
    for n in g.nodes.values():
        if n.status == "Failed":
            n.status = "Operational"
    ok = [nid for nid in relays if g.find_path(srcs[0].id, snks[0].id, excluded_nodes={nid})]
    return ok or relays


def _episode_graph(graph: NetworkGraph, node_id: int, fail_time: float) -> NetworkGraph:
    """A copy of the network where only `node_id` fails at `fail_time` (the user's network is not changed)."""
    g = NetworkGraph.from_dict(graph.to_dict())
    for n in g.nodes.values():
        if n.status == "Failed":
            n.status = "Operational"
        n.failure_time = None
    g.failure_config.failed_nodes = [node_id]
    g.failure_config.failed_links = []
    g.failure_config.failure_time = float(fail_time)
    g.nodes[node_id].status = "Failed"
    return g


def _change_text(diff: dict) -> str:
    parts = []
    if diff["nodes_added"]:
        parts.append("sensors added: " + ", ".join(map(str, diff["nodes_added"])))
    if diff["nodes_removed"]:
        parts.append("sensors removed: " + ", ".join(map(str, diff["nodes_removed"])))
    if diff["links_added"]:
        parts.append("new links: " + ", ".join(l.replace("-", "↔") for l in diff["links_added"]))
    if diff["links_removed"]:
        parts.append("lost links: " + ", ".join(l.replace("-", "↔") for l in diff["links_removed"]))
    return "; ".join(parts)


def render_training_view() -> None:
    render_header(
        "Training the RL Agent",
        "Each simulation is one training episode. The agent keeps its Q-tables between episodes, so it gets better over time.",
    )
    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")
    graph: NetworkGraph = st.session_state.network_graph

    explain_box(
        "<strong>How the agent learns (Q-learning):</strong> every node keeps a small table "
        "<em>Q(node → neighbour)</em>. After each packet it updates one value:<br>"
        "&nbsp;&nbsp;<code>new Q = old Q + α × (reward + γ × neighbour's best Q − old Q)</code> &nbsp; with α = 0.3, γ = 0.9<br>"
        "Rewards: <strong>+5 to +10</strong> neighbour confirmed (more progress towards the sink = more reward), "
        "<strong>+20</strong> delivered to the sink, <strong>−20</strong> no reply (timeout).<br>"
        "While training, 10% of decisions try a random neighbour (exploration) so the agent can discover better paths."
    )

    # What the agent knows now (before / after you train)
    agent = agent_info(graph.name)
    st.markdown("### What the agent knows now")
    changes = network_changes(graph) if agent["exists"] else None
    if changes:
        render_alert(
            "<strong>The network changed since the agent last learned on it</strong> ("
            + _change_text(changes) + "). The old Q-values are still used and new links start at 0. "
            "After a big change, tick <strong>Start from scratch</strong> below for a clean start.",
            alert_type="warning",
        )
    if agent["exists"]:
        last = st.session_state.get("training_last")
        before_q = q_dict(last.get("before_q")) if (last and last.get("network") == graph.name) else {}
        st.caption(f"{agent['runs_trained']} episodes learned · last updated {agent['last_updated'] or '—'} · "
                   "Q(node → next hop), ★ = each sensor's best next hop"
                   + (" · ▲/▼ = change from the last training" if before_q else ""))
        st.markdown(_q_cards_html(agent["table"], before_q, set(graph.failure_config.failed_nodes)),
                    unsafe_allow_html=True)
    else:
        st.caption("Not trained yet: every Q-value is 0, so only the rules decide.")

    # ---------------- 1. Train ----------------
    st.markdown("### 1. Train the agent")
    t1, t2, t3, t4 = st.columns([1, 1, 1, 1])
    episodes = t1.slider("Episodes", 2, 15, 5)
    packets = t2.slider("Packets per episode", 20, 100, 40, step=10)
    fresh = t3.checkbox("Start from scratch (forget the old agent)", value=bool(changes))
    vary = t3.checkbox("Vary the failure in each episode", value=False,
                       help="Each episode fails a different sensor at a random time, so the agent "
                            "learns a backup for every sensor, not only for one failure.")
    go_train = t4.button("🎓 Train agent", type="primary", use_container_width=True, key="btn_train_agent")
    candidates = _failure_candidates(graph) if vary else []
    if vary:
        st.caption("Each episode: one of sensors **" + ", ".join(map(str, candidates))
                   + "** fails at a random time (taking turns). Your failure setting in Build Network is not changed.")
    else:
        st.caption(f"Failure condition used in every episode: **{failure_summary(graph)}** (change it in Build Network).")

    if st.session_state.get("training_error"):
        render_alert(st.session_state.pop("training_error"), alert_type="error")

    if go_train:
        if fresh:
            reset_agent(graph.name)
        before_info = agent_info(graph.name)
        before_count = before_info["runs_trained"]
        before_q = {str(n): {str(nb): q for nb, q in v.items()} for n, v in before_info["table"].items()}
        now = datetime.now()
        session = "train_" + now.strftime("%Y%m%d_%H%M%S")
        seed_base = int(now.timestamp()) % 9000   # new random situations in every session
        bar = st.progress(0.0, text="Starting training...")
        done = 0
        rng = random.Random(seed_base)
        order = list(candidates)
        rng.shuffle(order)
        for ep in range(1, episodes + 1):
            ep_graph = graph
            label = ""
            if vary and order:
                fail_node = order[(ep - 1) % len(order)]
                fail_time = max(5, round(rng.uniform(0.2, 0.6) * packets))
                ep_graph = _episode_graph(graph, fail_node, fail_time)
                label = f" (node {fail_node} fails at {fail_time}s)"
            bar.progress((ep - 1) / episodes, text=f"Episode {ep}/{episodes} running in NS-3{label}...")
            rec = run_with_agent(ep_graph, packet_count=packets, packet_interval=1.0, seed=seed_base + ep,
                                 use_trained_agent=True, learn=True, kind="training",
                                 training_session=session, episode=ep)
            if not rec.get("success"):
                st.session_state.training_error = f"Episode {ep} failed: {rec.get('message')}"
                break
            done += 1
        bar.progress(1.0, text=f"Training finished: {done} episodes.")
        if done:
            st.session_state.training_last = {
                "session": session, "network": graph.name, "done": done, "fresh": fresh, "vary": bool(vary and order),
                "before": before_count, "after": agent_info(graph.name)["runs_trained"], "before_q": before_q,
            }
        st.session_state.training_selected_session = session
        st.rerun()

    # Result of the training that just finished
    last = st.session_state.get("training_last")
    if last and last.get("network") == graph.name:
        render_alert(
            f"<strong>Training finished: {last['done']} episodes.</strong> The trained agent was updated: "
            f"episodes learned {last['before']} → <strong>{last['after']}</strong>"
            + (" (started from scratch)." if last["fresh"] else ".")
            + " Every later run that starts from the trained agent uses these new Q-values.",
            alert_type="success",
        )
        eps = sorted([r for r in list_runs("training") if r.get("training_session") == last["session"]],
                     key=lambda r: r.get("episode") or 0)
        _learning_charts(last["session"])
        if eps:
            with st.expander("Show the episode table", expanded=False):
                st.dataframe(pd.DataFrame([{
                    "Episode": r["episode"], "Run": r["run_id"], "Failure": r.get("failure_text", "—"),
                    "Delivered": f"{r['rx']}/{r['tx']}",
                    "PDR (%)": r["pdr"], "ACK timeouts": r["ack_timeouts"],
                    "Recovery (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—",
                } for r in eps]), use_container_width=True, hide_index=True)

    # ---------------- 2. Test: untrained vs trained ----------------
    st.markdown("### 2. Test: untrained vs trained agent")
    st.caption(
        "Runs the same network, same failure and same random seed twice with learning switched OFF: "
        "once with an empty agent (only the heuristic rules decide) and once with the trained agent."
    )
    if not graph.failure_config.failed_nodes:
        st.warning("No failure is set for this network, so both agents will just use the normal route. "
                   "Set a node to fail in **Build Network → Fault Injection** to see the self-healing difference.")
    if st.button("🧪 Run the comparison test", disabled=not agent_info(graph.name)["exists"]):
        res = {}
        with st.spinner("Running untrained agent..."):
            res["untrained"] = run_with_agent(graph, packet_count=50, seed=7, use_trained_agent=False, learn=False, kind="evaluation")
        with st.spinner("Running trained agent..."):
            res["trained"] = run_with_agent(graph, packet_count=50, seed=7, use_trained_agent=True, learn=False, kind="evaluation")
        if all(r.get("success") for r in res.values()):
            st.session_state.training_eval = {k: v["run_id"] for k, v in res.items()}
        else:
            render_alert("Comparison failed: " + "; ".join(str(r.get("message")) for r in res.values() if not r.get("success")), alert_type="error")
    if not agent_info(graph.name)["exists"]:
        st.caption("Train the agent first to enable this test.")

    ev = st.session_state.get("training_eval")
    if ev:
        u, t = load_run(ev["untrained"]), load_run(ev["trained"])
        if u and t and u.get("topology_name") == graph.name:
            has_fail = bool(u.get("failed_nodes"))
            comp = pd.DataFrame([
                {"Measure": "Packets delivered", "Untrained (rules only)": f"{u['rx']}/{u['tx']}", "Trained (rules + learned Q)": f"{t['rx']}/{t['tx']}"},
                {"Measure": "Delivery ratio (PDR)", "Untrained (rules only)": f"{u['pdr']:.1f}%", "Trained (rules + learned Q)": f"{t['pdr']:.1f}%"},
                {"Measure": "ACK timeouts (lost hops)", "Untrained (rules only)": u["ack_timeouts"], "Trained (rules + learned Q)": t["ack_timeouts"]},
                {"Measure": "Recovery time", "Untrained (rules only)": f"{u['recovery_time']:.2f}s" if u["recovery_time"] is not None else "no reroute needed",
                 "Trained (rules + learned Q)": f"{t['recovery_time']:.2f}s" if t["recovery_time"] is not None else "no reroute needed"},
                {"Measure": "Energy used", "Untrained (rules only)": f"{u['total_energy']:.1f} J", "Trained (rules + learned Q)": f"{t['total_energy']:.1f} J"},
                {"Measure": "Source's next hop BEFORE failure" if has_fail else "Source's next hop", "Untrained (rules only)": _first_hop_choices(u, True), "Trained (rules + learned Q)": _first_hop_choices(t, True)},
            ] + ([
                {"Measure": "Source's next hop AFTER failure", "Untrained (rules only)": _first_hop_choices(u, False), "Trained (rules + learned Q)": _first_hop_choices(t, False)},
            ] if has_fail else []))
            st.dataframe(comp, use_container_width=True, hide_index=True)
            if has_fail:
                explain_box(
                    "<strong>How to read this:</strong> the untrained agent only knows the rules, so it keeps using the shortest "
                    "route until the node actually fails and packets time out. The trained agent remembers from training which "
                    "neighbour was unreliable and which led to the sink, so it can choose the better path earlier."
                )
            st.caption("Note: a few ACK timeouts can happen even without failures - two acoustic packets can collide. "
                       "That is why a node needs 2 timeouts in a row before it marks a neighbour as failed.")

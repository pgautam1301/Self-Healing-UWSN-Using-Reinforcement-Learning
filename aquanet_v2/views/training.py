"""
training.py - "Training" tab: proof that the RL agent learns.

* Train: run several simulations (episodes) in a row; each starts from the
  Q-values the previous one learned.
* Learning curves: PDR / timeouts per episode and Q-values per episode.
* Untrained vs trained test: the same failure, same seed, learning OFF,
  once with an empty agent (rules only) and once with the trained agent.
"""

from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from models.uwsn_graph import NetworkGraph, get_template_topology
from theme import render_header, render_alert, COLOR_LIME_ACCENT, COLOR_WARM_SAND, COLOR_FAILURE_RED
from utils.rl_learning import agent_info, reset_agent
from utils.run_store import run_with_agent, list_runs, load_run, failure_summary, q_dict
from views.results_common import explain_box, PLOT_LAYOUT, render_metrics_row

LINE_COLORS = ["#C5D86D", "#E5A875", "#D96C63", "#8FBF9F", "#F1F0E8", "#B39DDB", "#7FB3A8", "#E8C547"]


def _agent_table(table):
    rows = []
    for node in sorted(table):
        nbs = table[node]
        best = max(nbs, key=nbs.get) if nbs else None
        for nb in sorted(nbs):
            rows.append({"Node": node, "Next hop": nb, "Q-value": round(nbs[nb], 2),
                         "Best choice": "★" if nb == best else ""})
    return pd.DataFrame(rows)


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

    agent = agent_info(graph.name)
    st.markdown("### 1. Current trained agent")
    a1, a2, a3 = st.columns([1, 1, 1])
    a1.metric("Network", graph.name)
    a2.metric("Episodes learned", agent["runs_trained"])
    a3.metric("Last updated", agent["last_updated"] or "—")
    if agent["table"]:
        with st.expander("Show the agent's Q-table (all nodes)", expanded=False):
            st.dataframe(_agent_table(agent["table"]), use_container_width=True, hide_index=True)
    else:
        st.caption("The agent has not been trained on this network yet — all Q-values are 0.")

    # ---------------- Train ----------------
    st.markdown("### 2. Train the agent")
    st.caption(f"Failure condition used in every episode: **{failure_summary(graph)}** (change it in Build Network).")
    t1, t2, t3, t4 = st.columns([1, 1, 1, 1])
    episodes = t1.slider("Episodes", 2, 15, 5)
    packets = t2.slider("Packets per episode", 20, 100, 40, step=10)
    fresh = t3.checkbox("Start from scratch (forget the old agent)", value=False)
    go_train = t4.button("🎓 Train agent", type="primary", use_container_width=True, key="btn_train_agent")

    if st.session_state.get("training_error"):
        render_alert(st.session_state.pop("training_error"), alert_type="error")

    if go_train:
        if fresh:
            reset_agent(graph.name)
        session = "train_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        bar = st.progress(0.0, text="Starting training...")
        done = 0
        for ep in range(1, episodes + 1):
            bar.progress((ep - 1) / episodes, text=f"Episode {ep}/{episodes} running in NS-3...")
            rec = run_with_agent(graph, packet_count=packets, packet_interval=1.0, seed=100 + ep,
                                 use_trained_agent=True, learn=True, kind="training",
                                 training_session=session, episode=ep)
            if not rec.get("success"):
                st.session_state.training_error = f"Episode {ep} failed: {rec.get('message')}"
                break
            done += 1
        bar.progress(1.0, text=f"Training finished: {done} episodes.")
        st.session_state.training_selected_session = session
        st.rerun()

    # ---------------- Learning curves ----------------
    st.markdown("### 3. Learning progress")
    runs = [r for r in list_runs("training") if r.get("topology_name") == graph.name]
    sessions = []
    for r in runs:
        if r.get("training_session") and r["training_session"] not in sessions:
            sessions.append(r["training_session"])
    if not sessions:
        st.info("No training yet for this network. Click **Train agent** above.")
    else:
        default = st.session_state.get("training_selected_session")
        idx = sessions.index(default) if default in sessions else 0
        sess = st.selectbox("Training session", sessions, index=idx,
                            format_func=lambda s: f"{s.replace('train_', '')} ({sum(1 for r in runs if r.get('training_session') == s)} episodes)")
        eps = sorted([r for r in runs if r.get("training_session") == sess], key=lambda r: r.get("episode") or 0)
        df = pd.DataFrame([{
            "Episode": r["episode"], "Run": r["run_id"], "Started from": "trained" if r["started_trained"] else "untrained",
            "Delivered": f"{r['rx']}/{r['tx']}", "PDR (%)": r["pdr"], "ACK timeouts": r["ack_timeouts"],
            "Recovery time (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—", "Energy used (J)": round(r["total_energy"] or 0, 2),
        } for r in eps])

        c1, c2 = st.columns(2)
        with c1:
            fig = go.Figure()
            fig.add_scatter(x=df["Episode"], y=df["PDR (%)"], mode="lines+markers", name="PDR (%)", line=dict(color=COLOR_LIME_ACCENT, width=3))
            fig.add_bar(x=df["Episode"], y=df["ACK timeouts"], name="ACK timeouts", marker_color=COLOR_FAILURE_RED, opacity=0.55, yaxis="y2")
            fig.update_layout(title="Delivery and timeouts per episode", height=330,
                              xaxis=dict(title="Episode", dtick=1), yaxis=dict(title="PDR (%)"),
                              yaxis2=dict(title="Timeouts", overlaying="y", side="right", showgrid=False), **PLOT_LAYOUT)
            st.plotly_chart(fig, use_container_width=True, theme=None, key="train_pdr")
        with c2:
            full = [load_run(r["run_id"]) for r in eps]
            full = [f for f in full if f]
            nodes = sorted({int(n) for f in full for n in f.get("q_after", {})})
            src_default = next((n["id"] for n in (full[0]["topology"]["nodes"] if full else []) if n.get("role") == "source"), None)
            node_sel = st.selectbox("Show Q-values of node", nodes, index=nodes.index(src_default) if src_default in nodes else 0) if nodes else None
            if node_sel is not None:
                fig2 = go.Figure()
                nbs = sorted({int(nb) for f in full for nb in q_dict(f.get("q_after")).get(node_sel, {})})
                for i, nb in enumerate(nbs):
                    ys = [q_dict(f.get("q_after")).get(node_sel, {}).get(nb) for f in full]
                    fig2.add_scatter(x=[f["episode"] for f in full], y=ys, mode="lines+markers",
                                     name=f"Q({node_sel}→{nb})", line=dict(color=LINE_COLORS[i % len(LINE_COLORS)], width=3))
                fig2.update_layout(title=f"How Node {node_sel}'s Q-values changed", height=330,
                                   xaxis=dict(title="Episode", dtick=1), yaxis=dict(title="Q-value (end of episode)"), **PLOT_LAYOUT)
                st.plotly_chart(fig2, use_container_width=True, theme=None, key="train_q")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption("Every episode is saved in **History**, where you can replay it and see its before/after tables.")

    # ---------------- Proof: untrained vs trained ----------------
    st.markdown("### 4. Test: untrained vs trained agent")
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
            st.caption(f"Saved in History as {u['run_id']} (untrained) and {t['run_id']} (trained).")

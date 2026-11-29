"""
simulate_simple.py - "Simulation" tab.

1. Shows the network built in "Build Network" and its failure condition.
2. Runs the real NS-3 simulation with the RL agent (trained or untrained).
3. Replays the packets with the live Q-table of every node.
4. Shows the before vs after comparison (Q-values, energy, routes, metrics).
"""

import streamlit as st

from models.uwsn_graph import NetworkGraph, get_template_topology
from theme import render_header, render_alert, set_active_section
from utils.ns3_topology_export import validate_graph_for_ns3
from utils.rl_learning import agent_info, network_changes
from utils.run_store import run_with_agent, failure_summary
from views.results_common import explain_box, render_replay, render_before_after


def render_simulate_view() -> None:
    render_header(
        "Simulation",
        "Run the real NS-3 underwater simulation. Watch packets move, see each node's Q-table learn, and compare before vs after.",
    )

    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")
    graph: NetworkGraph = st.session_state.network_graph

    ok, issues = graph.validate_topology()
    ns3_ok, ns3_issues, _ = validate_graph_for_ns3(graph)
    if not ok or not ns3_ok:
        render_alert("<strong>The network is not ready:</strong> " + " &bull; ".join(issues + ns3_issues), alert_type="warning")
        if st.button("Go to Build Network"):
            set_active_section("Build Network")
            st.rerun()
        return

    explain_box(
        "<strong>What happens in a run:</strong> the source sends packets to the sink through relay nodes using sound waves. "
        "Each node picks its next hop with <strong>score = 60% heuristic rules + 40% learned Q-value</strong>. "
        "When a neighbour stops replying (ACK timeout) its Q-value drops; after 2 timeouts the node marks it "
        "<em>failed</em> and sends through another neighbour. That is the self-healing."
    )

    agent = agent_info(graph.name)
    fail_txt = failure_summary(graph)
    c1, c2 = st.columns(2)
    c1.metric("Network", f"{len(graph.nodes)} nodes")
    c2.metric("Failure condition", fail_txt)
    if not graph.failure_config.failed_nodes:
        st.caption("Tip: set a node to fail in **Build Network → Fault Injection** to see self-healing.")
    if agent["exists"] and network_changes(graph):
        st.caption("⚠️ This network changed since the trained agent last learned on it. "
                   "You can retrain it from scratch in the **Training** tab.")

    with st.form("sim_form"):
        f1, f2, f3 = st.columns([1.2, 1.6, 1.2])
        with f1:
            packets = st.slider("Packets to send", 20, 150, int(st.session_state.get("simple_packets", 50)), step=10)
        with f2:
            start_mode = st.radio(
                "Start the agent from",
                ["Trained agent (what it learned before)", "Untrained agent (all Q = 0)"],
                index=0 if agent["exists"] else 1,
                help="The trained agent is the Q-tables saved from earlier runs on this network.",
            )
        with f3:
            learn = st.checkbox("Agent learns from this run", value=True,
                                help="If on, Q-values update during the run. Starting from the trained agent, "
                                     "the result is saved as the new trained agent. Starting untrained never "
                                     "overwrites an existing trained agent.")
            seed = st.number_input("Random seed", 1, 9999, int(st.session_state.get("simple_seed", 1)),
                                   help="A number that fixes the 'luck' of the run: the small random parts of "
                                        "underwater sound, such as delays, collisions and lost packets. The same "
                                        "seed with the same settings gives exactly the same result, so you can "
                                        "repeat a run. A different seed gives slightly different conditions, like "
                                        "testing on another day.")
        submitted = st.form_submit_button("▶ Run simulation", type="primary", use_container_width=True)

    if submitted:
        st.session_state.simple_packets = packets
        st.session_state.simple_seed = int(seed)
        use_agent = start_mode.startswith("Trained")
        if use_agent and not agent["exists"]:
            st.info("No trained agent yet for this network — starting untrained.")
        # An untrained run never overwrites an existing trained agent (it would erase all earlier learning).
        # It only becomes the agent when none exists yet. To restart learning on purpose use
        # Training -> "Start from scratch".
        update_agent = use_agent or not agent["exists"]
        with st.spinner("Running NS-3 simulation in WSL..."):
            rec = run_with_agent(graph, packet_count=int(packets), packet_interval=1.0, seed=int(seed),
                                 use_trained_agent=use_agent, learn=learn, kind="simulation",
                                 update_agent=update_agent)
        if rec.get("success"):
            st.session_state.simple_last_record = rec
            note = ""
            if learn and not update_agent:
                note = (" It learned from zero for this run only — your trained agent "
                        f"({agent['runs_trained']} runs) was kept unchanged.")
            st.success(f"Simulation finished ({rec.get('duration_s', 0):.1f}s). Saved as {rec['run_id']}.{note}")
        else:
            render_alert(f"<strong>Simulation failed:</strong> {rec.get('message')}", alert_type="error")

    rec = st.session_state.get("simple_last_record")
    if rec and rec.get("topology_name") == graph.name:
        st.markdown(f"### Live replay — {rec['run_id']}")
        render_replay(rec, key="sim_replay")
        st.markdown("### Results — before vs after this simulation")
        render_before_after(rec, key="sim_ba")
    elif rec:
        st.caption("The last run used a different network. Run again to see results for this one.")

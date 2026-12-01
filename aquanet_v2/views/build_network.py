"""
build_network.py - Section 2: Interactive Underwater Network Builder for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks
Strict Theme Requirement: NO BLUE. Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import streamlit as st
import streamlit.components.v1 as components
from typing import Dict, Any, List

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
    render_card,
    render_metric_pill,
    render_alert,
    render_badge,
    set_active_section
)
from models.uwsn_graph import NetworkGraph, Node, Link, get_template_topology, generate_network
from utils.network_identity import demo_network
from utils.run_store import failure_summary
from components.network_canvas import render_network_canvas, render_network_canvas_html


def apply_canvas_event_to_graph(
    graph: NetworkGraph,
    event: Any,
    session_state: Any
) -> bool:
    """
    Applies a bidirectional canvas component event to the authoritative NetworkGraph.
    Uses event_id deduplication so each user action runs exactly once.
    Returns True if NetworkGraph was mutated (caller should st.rerun()).
    """
    if not isinstance(event, dict):
        return False

    event_id = event.get("event_id")
    if event_id is not None and session_state.get("last_canvas_event_id") == event_id:
        return False

    if event_id is not None:
        session_state["last_canvas_event_id"] = event_id

    action = event.get("action")
    payload = event.get("payload") or {}

    if action == "add_node":
        node_dict = payload.get("node")
        if isinstance(node_dict, dict):
            new_node = Node.from_dict(node_dict)
            if new_node.id not in graph.nodes:
                graph.add_node(new_node, auto_link=False)
                session_state["selected_node_id"] = new_node.id
                session_state["launch_error"] = None
                return True
        return False

    if action == "connect_link":
        u_raw = payload.get("source_id")
        v_raw = payload.get("target_id")
        if u_raw is not None and v_raw is not None:
            u, v = int(u_raw), int(v_raw)
            if u != v and u in graph.nodes and v in graph.nodes:
                if graph.has_link(u, v):
                    # Duplicate link prevented
                    return False
                link = graph.add_link(u, v)
                if link is not None:
                    session_state["selected_node_id"] = v
                    session_state["launch_error"] = None
                    return True
        return False

    if action == "move_node":
        nid = payload.get("node_id")
        if nid is not None and int(nid) in graph.nodes:
            node = graph.nodes[int(nid)]
            node.x = float(payload.get("x", node.x))
            node.y = float(payload.get("y", node.y))
            node.depth = float(payload.get("depth", node.depth))
            graph.recompute_all_distances()
            session_state["selected_node_id"] = int(nid)
            return True
        return False

    if action == "delete_node":
        nid = payload.get("node_id")
        if nid is not None and graph.remove_node(int(nid)):
            if session_state.get("selected_node_id") == int(nid):
                session_state["selected_node_id"] = None
            return True
        return False

    if action == "delete_link":
        lid = str(payload.get("link_id", ""))
        if lid and "-" in lid:
            parts = lid.split("-", 1)
            try:
                u, v = int(parts[0]), int(parts[1])
                if graph.remove_link(u, v):
                    return True
            except ValueError:
                pass
        return False

    if action == "select_node":
        sel_nid = payload.get("selected_node_id")
        if sel_nid is not None and session_state.get("selected_node_id") != int(sel_nid):
            session_state["selected_node_id"] = int(sel_nid)
            return True
        return False

    if action == "reset_canvas":
        # back to the network you last loaded or generated (Demo network / Empty canvas / Generate)
        start = session_state.get("bn_start")
        g_dict = start if isinstance(start, dict) else event.get("graph")
        if isinstance(g_dict, dict):
            session_state["network_graph"] = NetworkGraph.from_dict(g_dict)
            session_state["selected_node_id"] = None
            return True
        return False

    return False


def render_build_network_view():
    """Renders the comprehensive Build Network section."""

    render_header(
        "Build Network",
        "Place sensors, choose which one fails, then run the simulation."
    )

    # 1. Ensure Session State Initialization
    if "network_graph" not in st.session_state:
        st.session_state.network_graph = demo_network()

    graph: NetworkGraph = st.session_state.network_graph
    if st.session_state.pop("qs_reset_form", False):
        st.session_state.pop("multi_fail_nodes", None)
        st.session_state.pop("slider_fail_time", None)

    if "selected_node_id" not in st.session_state:
        st.session_state.selected_node_id = None
    if "builder_active_tab" not in st.session_state:
        st.session_state.builder_active_tab = "Templates & Nodes"

    # Display Launch Simulation Validation Error if any
    if st.session_state.get("launch_error"):
        error_items = " &bull; ".join(st.session_state.launch_error)
        render_alert(
            f"<strong>Cannot Launch Simulation:</strong> {error_items}. "
            "Please ensure both an Application Source and a Surface Gateway Sink exist and are connected via acoustic links.",
            alert_type="error"
        )

    def _start_from(g: NetworkGraph) -> None:
        """Load a network and remember it as the 'Reset' point."""
        st.session_state.network_graph = g
        st.session_state.bn_start = g.to_dict()
        st.session_state.selected_node_id = None
        st.session_state.launch_error = None

    # 2. One start bar: demo network / empty canvas | or generate a network
    with st.container(border=True):
        c_start, c_gen = st.columns([1.15, 3])
        with c_start:
            st.caption("Start with (demo = the 7-node network of our results)")
            b1, b2 = st.columns(2)
            if b1.button("Demo network", use_container_width=True, key="btn_demo_network"):
                _start_from(demo_network())
                st.rerun()
            if b2.button("Empty canvas", use_container_width=True, key="btn_empty_canvas"):
                _start_from(NetworkGraph(name="Empty Canvas"))
                st.rerun()
        with c_gen:
            # a form: all values are sent together with the click, so one click = one network
            with st.form("generate_network_form", border=False):
                st.caption("or generate a network: one source on the sea floor, one sink at the surface, sensors in "
                           "between. Press again for a different one (#2, #3, …).")
                g1, g2, g3, g4 = st.columns([1.0, 1.0, 1.0, 1.0])
                gen_n = g1.number_input("Sensors", min_value=2, value=int(st.session_state.get("gen_n", 12)),
                                        step=1, label_visibility="collapsed")
                gen_layout = g2.selectbox("Layout", ["Grid", "Random"], label_visibility="collapsed",
                                          index=0 if st.session_state.get("gen_layout_v", "Grid") == "Grid" else 1)
                gen_range = g3.number_input("Range (m)", min_value=50, label_visibility="collapsed",
                                            value=int(st.session_state.get("gen_range", 250)), step=10)
                if g4.form_submit_button("Generate", use_container_width=True):
                    st.session_state.gen_n, st.session_state.gen_range = int(gen_n), int(gen_range)
                    st.session_state.gen_layout_v = gen_layout
                    counter = st.session_state.setdefault("gen_counter", {})
                    key = f"{int(gen_n)}|{gen_layout}|{int(gen_range)}"
                    counter[key] = counter.get(key, 0) + 1
                    _start_from(generate_network(int(gen_n), gen_layout.lower(), float(gen_range),
                                                 variant=counter[key]))
                    st.rerun()
                st.caption("sensors · layout · range in metres")

    # 3. One status line: which network, is it ready, what fails
    ident = st.session_state.get("network_identity") or {}
    is_valid, validation_issues = graph.validate_topology()
    routing_info = graph.compute_simulation_routing()
    if ident.get("status") == "matched":
        ep = ident.get("episodes", 0)
        who = (f"<strong>{ident.get('display')}</strong> — saved network, using its trained agent "
               f"({ep} episode{'s' if ep != 1 else ''} learned)")
    elif ident.get("status") == "new":
        who = f"<strong>{ident.get('display')}</strong> — new network, not trained yet"
    else:
        who = "<strong>Empty canvas</strong> — add sensors with the canvas buttons"
    hops = max(0, len(routing_info.get("primary_path") or []) - 1)
    ready = (f"{len(graph.nodes)} nodes · route found ({hops} hops)" if is_valid
             else "not ready: " + "; ".join(validation_issues))
    sep = f"<span style='color:{COLOR_MUTED_TEXT}; margin:0 10px;'>|</span>"
    st.markdown(
        f"<div style='background:{COLOR_DARK_MOSS}; border:1px solid #3B5A4B; border-left:4px solid "
        f"{COLOR_LIME_ACCENT if is_valid else COLOR_FAILURE_RED}; border-radius:8px; padding:9px 14px; "
        f"font-size:0.88rem; color:{COLOR_OFF_WHITE}; margin:4px 0 10px 0;'>"
        f"{who}{sep}{ready}{sep}Failure: {failure_summary(graph)}</div>",
        unsafe_allow_html=True
    )

    # 4. Main Canvas & Property Inspector Grid
    col_canvas, col_inspector = st.columns([3.4, 2.0])

    # The node shown in the Node Editor and the node highlighted on the canvas are always the same one:
    # if nothing (or a deleted node) is selected, select the first node before drawing the canvas.
    if graph.nodes and st.session_state.selected_node_id not in graph.nodes:
        st.session_state.selected_node_id = sorted(graph.nodes.keys())[0]

    with col_canvas:
        # Render the bidirectional HTML5 / SVG Canvas component
        canvas_event = render_network_canvas(
            graph.to_dict(),
            selected_node_id=st.session_state.selected_node_id,
            canvas_height=580,
            key="network_canvas_component"
        )
        if apply_canvas_event_to_graph(graph, canvas_event, st.session_state):
            st.rerun()

        # Quick legend bar below canvas
        st.markdown(
            f"""
            <div style="display: flex; gap: 14px; flex-wrap: wrap; background-color: {COLOR_DARK_MOSS}; padding: 10px 16px; border-radius: 8px; border: 1px solid #3B5A4B; font-size: 0.82rem; margin-top: 4px;">
                <span style="color: {COLOR_LIME_ACCENT}; font-weight: 600;">● Source (Seafloor)</span>
                <span style="color: {COLOR_MUTED_GREEN}; font-weight: 600;">● Acoustic Sensor / Relay</span>
                <span style="color: {COLOR_WARM_SAND}; font-weight: 600;">● Surface Sink / Gateway</span>
                <span style="color: {COLOR_FAILURE_RED}; font-weight: 600;">● Failed Node (Scheduled)</span>
                <span style="color: {COLOR_FAILURE_RED}; font-weight: 600;">··· Too far (not in range, never used)</span>
                <span style="color: {COLOR_MUTED_TEXT};">| Links appear automatically between sensors in range</span>
            </div>
            """,
            unsafe_allow_html=True
        )

    with col_inspector:
        # Inspector Tabs
        tab_node, tab_fault, tab_quick, tab_link = st.tabs(["Node Editor", "Fault Injection", "Quick setup", "Links"])

        with tab_quick:
            _quick_setup(graph)

        # TAB 1: NODE EDITOR
        with tab_node:
            if not graph.nodes:
                st.info("No nodes yet. Use + Sensor / + Source / + Sink on the canvas.")
            else:
                node_ids = sorted(list(graph.nodes.keys()))
                curr_sel = st.session_state.selected_node_id
                default_idx = node_ids.index(curr_sel) if curr_sel in node_ids else 0

                # A node clicked on the canvas (or just added) must also show in the dropdown.
                # A keyed selectbox keeps its own value, so push the new selection into it first.
                if curr_sel in node_ids and st.session_state.get("node_inspect_selector") != curr_sel:
                    st.session_state["node_inspect_selector"] = curr_sel
                elif st.session_state.get("node_inspect_selector") not in node_ids:
                    st.session_state["node_inspect_selector"] = node_ids[default_idx]

                selected_id = st.selectbox(
                    "Select Node to Inspect",
                    node_ids,
                    key="node_inspect_selector",
                    on_change=lambda: st.session_state.update(
                        selected_node_id=st.session_state["node_inspect_selector"]),
                    format_func=lambda nid: f"Node {nid} ({graph.nodes[nid].role.capitalize()})"
                )
                st.session_state.selected_node_id = selected_id
                target_node = graph.nodes[selected_id]

                # Edit fields inside form for Enter key submission and seamless typing
                # widget keys change whenever the node changes (loaded, generated, renumbered or dragged),
                # so the editor always shows the node's current values, never old ones
                _n = target_node
                wk = f"{selected_id}_{abs(hash((st.session_state.network_graph.name, _n.x, _n.y, _n.depth, _n.energy, _n.tx_range, _n.role, _n.name, _n.status))) % 10**9}"
                with st.form(key=f"node_editor_form_{wk}"):
                    new_name = st.text_input("Node Label / Name", value=target_node.name, key=f"name_input_{wk}")
                    role_opts = ["source", "relay", "sensor", "sink"]
                    role_idx = role_opts.index(target_node.role) if target_node.role in role_opts else 1
                    new_role = st.selectbox("Role", role_opts, index=role_idx, key=f"role_input_{wk}")

                    c_x, c_y = st.columns(2)
                    with c_x:
                        new_x = st.number_input("Position X (px)", value=float(target_node.x), step=10.0, key=f"x_input_{wk}")
                    with c_y:
                        new_y = st.number_input("Position Y (px)", value=float(target_node.y), step=10.0, key=f"y_input_{wk}")

                    new_depth = st.slider("Depth (meters from surface)", 0.0, 100.0, float(target_node.depth), step=1.0, key=f"depth_input_{wk}")
                    new_energy = st.slider("Initial Energy (J)", 0.0, 100.0, float(target_node.energy), step=5.0, key=f"energy_input_{wk}")
                    new_range = st.slider("Acoustic Range (m)", 100.0, 450.0, float(target_node.tx_range), step=10.0, key=f"range_input_{wk}")

                    status_opts = ["Operational", "Low Battery", "Failed"]
                    stat_idx = status_opts.index(target_node.status) if target_node.status in status_opts else 0
                    new_status = st.selectbox("Node Status", status_opts, index=stat_idx, key=f"status_input_{wk}")

                    submitted_n = st.form_submit_button("Apply Node Changes (Enter ↵)", use_container_width=True)
                    if submitted_n:
                        target_node.name = new_name
                        target_node.role = new_role
                        target_node.x = new_x
                        target_node.y = new_y
                        target_node.depth = new_depth
                        target_node.energy = new_energy
                        target_node.tx_range = new_range
                        target_node.status = new_status
                        graph.recompute_all_distances()
                        st.success(f"Updated Node {selected_id}")
                        st.rerun()

                if st.button("Delete Node", key=f"btn_del_node_{selected_id}", use_container_width=True):
                    graph.remove_node(selected_id)
                    st.session_state.selected_node_id = None
                    st.warning(f"Deleted Node {selected_id}")
                    st.rerun()

        # TAB 2: LINKS (read-only) - links follow acoustic range automatically
        with tab_link:
            st.markdown(
                f"<div style='font-size:0.85rem; color:{COLOR_MUTED_TEXT}; margin-bottom:8px;'>"
                "Links are not drawn by hand. Underwater sound reaches every sensor in range, so two sensors are "
                "linked when their distance is within <b>both</b> acoustic ranges (data one way, reply back). "
                "To change links, move a sensor or change its range in the Node Editor.</div>",
                unsafe_allow_html=True
            )
            graph.sync_links_with_range()
            if not graph.links:
                st.info("No sensors are within range of each other yet. Move them closer or increase their range.")
            else:
                import pandas as pd
                rows = []
                for lid in sorted(graph.links, key=lambda k: (graph.links[k].status == "Too far", graph.links[k].distance)):
                    l = graph.links[lid]
                    n1, n2 = graph.nodes.get(l.source_id), graph.nodes.get(l.target_id)
                    reach = min(n1.tx_range, n2.tx_range) if (n1 and n2) else 0.0
                    rows.append({
                        "Link": f"{l.source_id} ↔ {l.target_id}",
                        "Distance (m)": round(l.distance, 1),
                        "Range limit (m)": round(reach, 1),
                        "Status": "Too far (not used)" if l.status == "Too far" else "In range",
                        "Sound delay (ms)": round(l.distance / 1500.0 * 1000, 1),
                    })
                df = pd.DataFrame(rows)
                st.dataframe(
                    df.style.map(lambda v: f"color: {COLOR_FAILURE_RED}" if str(v).startswith("Too far") else f"color: {COLOR_LIME_ACCENT}",
                                 subset=["Status"]).format(
                        {"Distance (m)": "{:.0f}", "Range limit (m)": "{:.0f}", "Sound delay (ms)": "{:.0f}"}),
                    use_container_width=True, hide_index=True,
                )
                n_far = sum(1 for r in rows if r["Status"].startswith("Too far"))
                st.caption(
                    f"{len(rows) - n_far} links in range" + (f", {n_far} too far (shown red dotted on the canvas)." if n_far else ".")
                    + " Sound delay = distance ÷ 1500 m/s."
                )

        # TAB 3: FAULT INJECTION CONFIGURATION
        with tab_fault:
            st.markdown(
                f"<div style='font-size:0.85rem; color:{COLOR_MUTED_TEXT}; margin-bottom:8px;'>"
                "Choose which sensor(s) will break and when, to test self-healing:</div>",
                unsafe_allow_html=True
            )

            fc = graph.failure_config
            avail_nodes = sorted([nid for nid in graph.nodes.keys() if graph.nodes[nid].role not in ("source", "sink")])

            with st.form(key="form_fault_schedule"):
                fail_nodes_selected = st.multiselect(
                    "Inject Node Failure (Halts Transceiver)",
                    avail_nodes,
                    default=[nid for nid in fc.failed_nodes if nid in avail_nodes],
                    key="multi_fail_nodes",
                    help="Select intermediate relay nodes that will experience sudden hardware/power outage."
                )

                # (Severed-link injection removed: underwater sound reaches every sensor in range,
                #  so NS-3 cannot cut a single link. Node failure is the real test.)

                fail_time = st.slider(
                    "Failure Trigger Timestamp (t_fail in seconds)",
                    min_value=5.0,
                    max_value=max(60.0, float(fc.failure_time)),
                    value=float(max(5.0, fc.failure_time)),
                    step=1.0,
                    key="slider_fail_time",
                    help="Simulation time at which the scheduled fault injection occurs."
                )

                submitted_f = st.form_submit_button("Apply Fault Schedule (Enter ↵)", use_container_width=True)
                if submitted_f:
                    fc.failed_nodes = fail_nodes_selected
                    fc.failed_links = []
                    fc.failure_time = fail_time
                    for nid, n in graph.nodes.items():
                        n.failure_time = None          # one time for all (Quick setup can stagger them)
                        if nid in fail_nodes_selected:
                            n.status = "Failed"
                        elif n.status == "Failed":
                            n.status = "Operational"
                    st.success("Fault injection schedule configured!")
                    st.rerun()

            if st.button("Clear All Faults", key="btn_clear_faults", use_container_width=True):
                fc.failed_nodes = []
                fc.failed_links = []
                for n in graph.nodes.values():
                    n.failure_time = None
                    if n.status == "Failed":
                        n.status = "Operational"
                st.session_state.pop("multi_fail_nodes", None)
                st.info("All faults cleared.")
                st.rerun()

            # Dynamic Path Prediction & Discovered Routes
            st.markdown("---")
            st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.85rem;'>ROUTING PREVIEW (estimate, not the simulation)</strong>", unsafe_allow_html=True)
            r_info = graph.compute_simulation_routing()
            p_path = r_info.get("primary_path", [])
            rec_path = r_info.get("recovery_path", [])

            p_str = " -> ".join([str(n) for n in p_path]) if p_path else "None"
            rec_str = " -> ".join([str(n) for n in rec_path]) if rec_path else "None"

            srcs_avail = graph.get_valid_source_nodes() or graph.get_source_nodes()
            snks_avail = graph.get_sink_nodes()
            disc_paths = []
            if srcs_avail and snks_avail:
                disc_paths = graph.find_all_simple_paths(srcs_avail[0].id, snks_avail[0].id, max_paths=8)

            st.markdown(
                f"""
                <div style="background-color:{COLOR_DEEP_FOREST}; border:1px solid #3B5A4B; padding:10px; border-radius:6px; font-size:0.82rem; margin-top:6px;">
                    <div><span style="color:{COLOR_LIME_ACCENT}; font-weight:600;">Expected normal path:</span> <code>{p_str}</code></div>
                    <div style="margin-top:4px;"><span style="color:{COLOR_WARM_SAND}; font-weight:600;">Expected detour if the sensor fails:</span> <code>{rec_str}</code></div>
                    <div style="margin-top:4px; font-size:0.75rem; color:{COLOR_MUTED_TEXT};">Estimate only: cheapest path without the failed sensor (short, good links). In the simulation each sensor picks its own next hop with rules + Q-learning, which forms the real detour.</div>
                    <div style="margin-top:4px;"><span style="color:{COLOR_MUTED_TEXT}; font-weight:600;">Discovered End-to-End Paths:</span> <strong>{len(disc_paths)}</strong> loop-free route(s)</div>
                    <div style="margin-top:6px; font-size:0.75rem; color:{COLOR_MUTED_TEXT};">
                        Backup path exists: {'Yes' if r_info.get('has_recovery') else 'No (add a backup sensor, or no failure is set)'}
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )
            # No manual route choice: each sensor picks its own next hop (rules + Q-learning) during the simulation.
            if disc_paths:
                st.caption("Possible paths (the agent chooses among these by itself): " +
                           " · ".join(" → ".join(str(nid) for nid in pt) for pt in disc_paths))

    # 5. Bottom Navigation Shortcut to Simulation View
    st.markdown("---")
    bot_c1, bot_c2 = st.columns([3, 1])
    with bot_c1:
        st.markdown(
            f"<div style='color:{COLOR_MUTED_TEXT}; font-size:0.88rem; padding-top:6px;'>"
            "When you are satisfied with your topology and fault injection schedule, switch to the <strong>Simulation</strong> tab to animate acoustic packet delivery."
            "</div>",
            unsafe_allow_html=True
        )
    with bot_c2:
        if st.button("Launch Simulation >>", use_container_width=True, key="btn_launch_simulation"):
            is_valid, validation_issues = graph.validate_topology()
            if not is_valid:
                st.session_state.launch_error = validation_issues
                st.rerun()
            else:
                st.session_state.launch_error = None
                st.session_state.sim_auto_start = True
                set_active_section("Simulation")
                st.rerun()


# ---------------------------------------------------------------------------------------------
# Quick setup (bulk tools for big networks)
# ---------------------------------------------------------------------------------------------
def _relay_ids(graph: NetworkGraph) -> list:
    return sorted(nid for nid, n in graph.nodes.items() if n.role not in ("source", "sink"))


def _path_exists_without(graph: NetworkGraph, failed) -> bool:
    srcs, snks = graph.get_source_nodes(), graph.get_sink_nodes()
    if not srcs or not snks:
        return False
    g = NetworkGraph.from_dict(graph.to_dict())
    g.sync_links_with_range()
    for n in g.nodes.values():
        n.status = "Operational"
    return bool(g.find_path(srcs[0].id, snks[0].id, excluded_nodes=set(failed)))


def _apply_failures(graph: NetworkGraph, ids, t0: float, stagger_dt, what: str) -> None:
    """Set these sensors to fail (all at t0, or one after another every stagger_dt seconds)."""
    ids = [int(i) for i in ids]
    fc = graph.failure_config
    fc.failed_nodes = ids
    fc.failed_links = []
    fc.failure_time = float(t0)
    for nid, n in graph.nodes.items():
        n.failure_time = None
        if n.status == "Failed":
            n.status = "Operational"
    for k, nid in enumerate(ids):
        graph.nodes[nid].status = "Failed"
        if stagger_dt:
            graph.nodes[nid].failure_time = float(t0 + k * stagger_dt)
    # keep the Fault Injection form in step with what was just set
    # the Fault Injection form forgets its old values on the next run, so it shows these
    st.session_state.qs_reset_form = True
    when = (f"one after another from {t0:.0f} s, every {stagger_dt:.0f} s" if stagger_dt and len(ids) > 1
            else f"at {t0:.0f} s")
    ok = _path_exists_without(graph, ids)
    st.session_state.qs_msg = (
        f"{what}: sensor{'s' if len(ids) != 1 else ''} {', '.join(map(str, ids)) or '—'} "
        f"fail{'s' if len(ids) == 1 else ''} {when}. "
        + ("A path from source to sink still exists without them."
           if ok else "Warning: without all of them the source cannot reach the sink at all."), ok)


def _quick_setup(graph: NetworkGraph) -> None:
    """Bulk tools for big networks; they fill the Fault Injection tab and the node settings."""
    import random as _random
    from views.training import _current_route, _relays_on_route

    msg = st.session_state.pop("qs_msg", None)
    if msg:
        (st.success if msg[1] else st.warning)(msg[0])

    relays_all = _relay_ids(graph)
    route, route_from = _current_route(graph)
    route_relays = [n for n in route[1:-1] if n in graph.nodes and graph.nodes[n].role not in ("source", "sink")]
    st.caption("Route now: " + (" → ".join(map(str, route)) or "—"))

    st.markdown("**Fail many sensors** (fills the Fault Injection tab)")
    t1, t2 = st.columns(2)
    t0 = t1.number_input("Failure time (s)", min_value=5, value=int(graph.failure_config.failure_time or 15),
                         step=1, key="qs_t0")
    dt = t2.number_input("Then every (s)", min_value=1, value=5, step=1, key="qs_dt",
                         help="Used when 'One after another' is on.")
    stagger = st.toggle("One after another", key="qs_stagger",
                        help="Instead of all at once, the sensors fail one by one, every few seconds.")
    step = float(dt) if stagger else None

    r1, r2 = st.columns(2)
    if r1.button("Route's middle relay", use_container_width=True, key="qs_route_mid", disabled=not route_relays):
        _apply_failures(graph, _relays_on_route(graph, route, 1), t0, step, "Route's middle relay")
        st.rerun()
    if r2.button("All route relays", use_container_width=True, key="qs_route_all", disabled=not route_relays):
        _apply_failures(graph, route_relays, t0, step, "All route relays")
        st.rerun()

    n1, n2 = st.columns(2)
    n_rand = n1.number_input("How many", min_value=1, max_value=max(1, len(relays_all)),
                             value=min(5, max(1, len(relays_all))), step=1, key="qs_nrand")
    n2.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if n2.button("Random sensors", use_container_width=True, key="qs_rand", disabled=not relays_all,
                 help="A path from source to sink is always kept."):
        rnd = _random.Random()
        pool, chosen = list(relays_all), []
        rnd.shuffle(pool)
        for nid in pool:
            if len(chosen) >= int(n_rand):
                break
            if _path_exists_without(graph, chosen + [nid]):
                chosen.append(nid)
        _apply_failures(graph, chosen, t0, step, f"{len(chosen)} random sensors")
        st.rerun()

    a1, a2 = st.columns(2)
    centre = a1.selectbox("Area around sensor", relays_all, key="qs_centre") if relays_all else None
    radius = a2.number_input("Radius (m)", min_value=10, value=150, step=10, key="qs_radius")
    if st.button("Fail this area", use_container_width=True, key="qs_area", disabled=centre is None):
        cn = graph.nodes[centre]
        area = [nid for nid in relays_all if graph.nodes[nid].distance_to(cn) <= float(radius)]
        _apply_failures(graph, area, t0, step, f"Area of {radius} m around sensor {centre}")
        st.rerun()

    st.markdown("**Batteries**")
    v1, v2 = st.columns(2)
    v_all = v1.number_input("Battery for all (J)", min_value=1, value=100, step=5, key="qs_b_all")
    v2.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if v2.button("Set for all", use_container_width=True, key="qs_b_all_btn"):
        for n in graph.nodes.values():
            n.energy = float(v_all)
        st.session_state.qs_msg = (f"Every node now starts with {v_all} J.", True)
        st.rerun()
    w1, w2 = st.columns(2)
    lo = w1.number_input("Random from (J)", min_value=1, value=40, step=5, key="qs_b_lo")
    hi = w2.number_input("to (J)", min_value=1, value=100, step=5, key="qs_b_hi")
    if st.button("Random battery for sensors", use_container_width=True, key="qs_b_rand_btn"):
        rnd = _random.Random()
        a_, b_ = sorted((float(lo), float(hi)))
        for n in graph.nodes.values():
            if n.role not in ("source", "sink"):
                n.energy = float(round(rnd.uniform(a_, b_)))
        st.session_state.qs_msg = (f"Sensor batteries set at random between {a_:.0f} and {b_:.0f} J "
                                   "(source and sink unchanged).", True)
        st.rerun()
    x1, x2 = st.columns(2)
    v_low = x1.number_input("Low battery (J)", min_value=1, value=10, step=1, key="qs_b_low")
    x2.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if x2.button("On the route", use_container_width=True, key="qs_b_low_btn", disabled=not route_relays,
                 help="Gives the route's relays this battery, so they may run out during a long run."):
        for nid in route_relays:
            graph.nodes[nid].energy = float(v_low)
        st.session_state.qs_msg = (f"Route relays {', '.join(map(str, route_relays))} now start with {v_low} J — "
                                   "they may run out during a long run (a natural failure).", True)
        st.rerun()

    st.markdown("**Range**")
    y1, y2 = st.columns(2)
    v_rng = y1.number_input("Range for all (m)", min_value=10, value=250, step=10, key="qs_range")
    y2.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if y2.button("Set for all", use_container_width=True, key="qs_range_btn"):
        for n in graph.nodes.values():
            n.tx_range = float(v_rng)
        graph.sync_links_with_range()
        st.session_state.qs_msg = (f"Every node's range is now {v_rng} m; links were redrawn.", True)
        st.rerun()

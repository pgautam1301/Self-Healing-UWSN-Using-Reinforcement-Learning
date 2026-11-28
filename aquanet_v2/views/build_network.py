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
from models.uwsn_graph import NetworkGraph, Node, Link, get_template_topology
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
        g_dict = event.get("graph")
        if isinstance(g_dict, dict):
            session_state["network_graph"] = NetworkGraph.from_dict(g_dict)
            session_state["selected_node_id"] = None
            return True
        return False

    return False


def render_build_network_view():
    """Renders the comprehensive Build Network section."""

    render_header(
        "Interactive Network Builder",
        "Construct custom underwater acoustic topologies, configure sensor depth profiles, and schedule dynamic fault injection."
    )

    # 1. Ensure Session State Initialization
    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")

    graph: NetworkGraph = st.session_state.network_graph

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

    # 2. Template Selection & Quick Action Bar
    top_c1, top_c2, top_c3, top_c4, top_c5 = st.columns([2.0, 1.1, 1.1, 1.1, 1.0])
    
    with top_c1:
        template_choice = st.selectbox(
            "Topology Templates",
            [
                "6-Node Verified Self-Healing",
                "12-Node Pipeline Grid",
                "Multi-Cluster Detour",
                "Empty Canvas"
            ],
            key="template_select",
            label_visibility="collapsed"
        )
    with top_c2:
        if st.button("Load Template", use_container_width=True, key="btn_load_template"):
            st.session_state.network_graph = get_template_topology(template_choice)
            st.session_state.selected_node_id = None
            st.session_state.launch_error = None
            st.rerun()
    with top_c3:
        if st.button("+ Sensor", use_container_width=True, key="btn_add_sensor_top"):
            new_id = max(graph.nodes.keys(), default=0) + 1
            if new_id == 199:
                new_id = 200
            idx = len(graph.nodes)
            nx = 170.0 + (idx % 4) * 170.0
            ny = 175.0 + ((idx // 4) % 3) * 120.0
            ndepth = float(max(0, min(100, round(((ny - 30.0) / 500.0) * 100))))
            new_node = Node(
                node_id=new_id,
                name=f"Sensor {new_id}",
                role="sensor",
                x=nx,
                y=ny,
                depth=ndepth,
                energy=100.0,
                tx_range=250.0
            )
            graph.add_node(new_node, auto_link=False)
            st.session_state.selected_node_id = new_id
            st.session_state.launch_error = None
            st.rerun()
    with top_c4:
        if st.button("+ Sink", use_container_width=True, key="btn_add_sink_top"):
            new_id = 199 if 199 not in graph.nodes else (max(graph.nodes.keys(), default=0) + 1)
            new_node = Node(
                node_id=new_id,
                name=f"Surface Sink {new_id}",
                role="sink",
                x=740.0,
                y=75.0,
                depth=5.0,
                energy=100.0,
                tx_range=260.0
            )
            graph.add_node(new_node, auto_link=False)
            st.session_state.selected_node_id = new_id
            st.session_state.launch_error = None
            st.rerun()
    with top_c5:
        if st.button("Reset Graph", use_container_width=True, key="btn_reset_graph_top"):
            st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")
            st.session_state.selected_node_id = None
            st.session_state.launch_error = None
            st.rerun()

    # 3. Network Readiness Validation Status
    is_valid, validation_issues = graph.validate_topology()
    routing_info = graph.compute_simulation_routing()

    if is_valid:
        primary_hops = " -> ".join([f"Node {nid}" for nid in routing_info.get("primary_path", [])])
        render_alert(
            f"<strong>Topology Ready:</strong> Source and Sink connected via primary path: <code>{primary_hops}</code>. "
            f"Total Nodes: <strong>{len(graph.nodes)}</strong> | Active Links: <strong>{len(graph.links)}</strong>",
            alert_type="success"
        )
    else:
        issue_str = " &nbsp;|&nbsp; ".join(validation_issues)
        render_alert(
            f"<strong>Topology Attention Required:</strong> {issue_str}",
            alert_type="warning"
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
                <span style="color: {COLOR_MUTED_TEXT};">| Click any node or link to inspect and modify below</span>
            </div>
            """,
            unsafe_allow_html=True
        )

    with col_inspector:
        # Inspector Tabs
        tab_node, tab_link, tab_fault = st.tabs(["Node Editor", "Link Editor", "Fault Injection"])

        # TAB 1: NODE EDITOR
        with tab_node:
            if not graph.nodes:
                st.info("No nodes in the network. Click '+ Add Node' above.")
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
                with st.form(key=f"node_editor_form_{selected_id}"):
                    new_name = st.text_input("Node Label / Name", value=target_node.name, key=f"name_input_{selected_id}")
                    role_opts = ["source", "relay", "sensor", "sink"]
                    role_idx = role_opts.index(target_node.role) if target_node.role in role_opts else 1
                    new_role = st.selectbox("Role", role_opts, index=role_idx, key=f"role_input_{selected_id}")

                    c_x, c_y = st.columns(2)
                    with c_x:
                        new_x = st.number_input("Position X (px)", value=float(target_node.x), step=10.0, key=f"x_input_{selected_id}")
                    with c_y:
                        new_y = st.number_input("Position Y (px)", value=float(target_node.y), step=10.0, key=f"y_input_{selected_id}")

                    new_depth = st.slider("Depth (meters from surface)", 0.0, 100.0, float(target_node.depth), step=1.0, key=f"depth_input_{selected_id}")
                    new_energy = st.slider("Initial Energy (J)", 0.0, 100.0, float(target_node.energy), step=5.0, key=f"energy_input_{selected_id}")
                    new_range = st.slider("Acoustic Range (m)", 100.0, 450.0, float(target_node.tx_range), step=10.0, key=f"range_input_{selected_id}")

                    status_opts = ["Operational", "Low Battery", "Failed"]
                    stat_idx = status_opts.index(target_node.status) if target_node.status in status_opts else 0
                    new_status = st.selectbox("Node Status", status_opts, index=stat_idx, key=f"status_input_{selected_id}")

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

        # TAB 2: LINK EDITOR
        with tab_link:
            st.markdown(f"<div style='font-size:0.85rem; color:{COLOR_MUTED_TEXT}; margin-bottom:8px;'>Connect or configure acoustic links between sensors:</div>", unsafe_allow_html=True)
            
            # Connect new link tool
            with st.expander("Connect New Link", expanded=True):
                node_keys = sorted(list(graph.nodes.keys()))
                if len(node_keys) < 2:
                    st.info("Add at least two nodes on the canvas to connect them.")
                else:
                    with st.form(key="form_connect_link"):
                        col_u, col_v = st.columns(2)
                        curr_sel = st.session_state.selected_node_id
                        u_idx = node_keys.index(curr_sel) if curr_sel in node_keys else 0
                        v_idx = 0 if u_idx == len(node_keys) - 1 else u_idx + 1

                        if st.session_state.get("link_add_u") not in node_keys:
                            st.session_state.pop("link_add_u", None)
                        if st.session_state.get("link_add_v") not in node_keys or st.session_state.get("link_add_v") == st.session_state.get("link_add_u"):
                            st.session_state.pop("link_add_v", None)

                        with col_u:
                            add_u = st.selectbox(
                                "Endpoint A",
                                node_keys,
                                index=u_idx,
                                key="link_add_u",
                                format_func=lambda nid: f"Node {nid} ({graph.nodes[nid].role.capitalize()})"
                            )
                        with col_v:
                            add_v = st.selectbox(
                                "Endpoint B",
                                node_keys,
                                index=v_idx,
                                key="link_add_v",
                                format_func=lambda nid: f"Node {nid} ({graph.nodes[nid].role.capitalize()})"
                            )

                        submitted_c = st.form_submit_button("Create Link (Enter ↵)", use_container_width=True)
                        if submitted_c:
                            if add_u == add_v:
                                st.error("Cannot connect a node to itself.")
                            else:
                                lid = f"{min(add_u, add_v)}-{max(add_u, add_v)}"
                                if lid in graph.links:
                                    st.warning(f"Link {lid} already exists between Node {add_u} and Node {add_v} (duplicate prevented).")
                                else:
                                    n1 = graph.nodes[add_u]
                                    n2 = graph.nodes[add_v]
                                    dist = n1.distance_to(n2)
                                    eff_range = max(n1.tx_range, n2.tx_range)
                                    link = graph.add_link(add_u, add_v)
                                    if link:
                                        if dist > eff_range:
                                            st.warning(f"Connected Node {add_u} ↔ Node {add_v} ({dist:.1f}m), but distance exceeds nominal acoustic range ({eff_range:.1f}m).")
                                        else:
                                            st.success(f"Connected Node {add_u} ↔ Node {add_v} ({dist:.1f}m).")
                                        st.rerun()
                                    else:
                                        st.warning("Could not establish link.")

            # Inspect existing link
            if not graph.links:
                st.info("No links currently exist. Create one above.")
            else:
                link_ids = sorted(list(graph.links.keys()))
                selected_lid = st.selectbox(
                    "Inspect Existing Link",
                    link_ids,
                    key="link_inspect_selector",
                    format_func=lambda lid: f"Link {lid} ({graph.links[lid].distance:.1f}m)"
                )
                target_link = graph.links[selected_lid]

                st.markdown(
                    f"""
                    <div style="background-color: {COLOR_DARK_MOSS}; padding: 10px; border-radius: 6px; margin-bottom: 10px; font-size: 0.85rem;">
                        <strong>Endpoints:</strong> Node {target_link.source_id} &lt;--&gt; Node {target_link.target_id}<br>
                        <strong>Physical Distance:</strong> {target_link.distance:.1f} meters<br>
                        <strong>Estimated Propagation Delay:</strong> {(target_link.distance / 1500.0 * 1000):.1f} ms
                    </div>
                    """,
                    unsafe_allow_html=True
                )

                with st.form(key=f"form_edit_link_{selected_lid}"):
                    new_quality = st.slider("Link Quality (0.0 to 1.0)", 0.1, 1.0, float(target_link.quality), step=0.05, key=f"lq_input_{selected_lid}")
                    link_status_opts = ["Active", "Weak", "Disabled"]
                    ls_idx = link_status_opts.index(target_link.status) if target_link.status in link_status_opts else 0
                    new_l_status = st.selectbox("Link State", link_status_opts, index=ls_idx, key=f"ls_input_{selected_lid}")

                    submitted_l = st.form_submit_button("Apply Link Changes (Enter ↵)", use_container_width=True)
                    if submitted_l:
                        target_link.quality = new_quality
                        target_link.status = new_l_status
                        st.success(f"Updated Link {selected_lid}")
                        st.rerun()

                if st.button("Sever Link", key=f"btn_sever_link_{selected_lid}", use_container_width=True):
                    graph.remove_link(target_link.source_id, target_link.target_id)
                    st.warning(f"Severed Link {selected_lid}")
                    st.rerun()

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
                    max_value=60.0,
                    value=float(fc.failure_time),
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
                    if n.status == "Failed":
                        n.status = "Operational"
                st.info("All faults cleared.")
                st.rerun()

            # Dynamic Path Prediction & Discovered Routes
            st.markdown("---")
            st.markdown(f"<strong style='color:{COLOR_LIME_ACCENT}; font-size:0.85rem;'>ROUTING PREVIEW &amp; PATH DISCOVERY</strong>", unsafe_allow_html=True)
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
                    <div><span style="color:{COLOR_LIME_ACCENT}; font-weight:600;">Shortest Normal Path:</span> <code>{p_str}</code></div>
                    <div style="margin-top:4px;"><span style="color:{COLOR_WARM_SAND}; font-weight:600;">Self-Healing Detour:</span> <code>{rec_str}</code></div>
                    <div style="margin-top:4px;"><span style="color:{COLOR_MUTED_TEXT}; font-weight:600;">Discovered End-to-End Paths:</span> <strong>{len(disc_paths)}</strong> loop-free route(s)</div>
                    <div style="margin-top:6px; font-size:0.75rem; color:{COLOR_MUTED_TEXT};">
                        Recovery active: {'Yes (alternate route available)' if r_info.get('has_recovery') else 'No detour needed / no alternative'}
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

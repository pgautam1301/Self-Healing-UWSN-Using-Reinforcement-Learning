"""
results_visualization.py - Plotly Visualizations for Actual NS-3 Simulation Results.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet Actual Simulation Results Visualizer
"""

import math
from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px


# Charcoal & Lavender Visual Tokens
COLOR_PRIMARY_BG = "#18181B"
COLOR_SECONDARY_GRID = "#27272A"
COLOR_ACCENT = "#C4B5FD"
COLOR_TEXT_MAIN = "#FAFAFA"
COLOR_TEXT_MUTED = "#A1A1AA"

# Semantic Node & Edge Tokens
COLOR_SOURCE = "#C4B5FD"      # Lavender
COLOR_SINK = "#34D399"        # Emerald
COLOR_SENSOR = "#A78BFA"      # Purple
COLOR_FAILED = "#EF4444"      # Crimson
COLOR_REROUTE = "#34D399"     # Emerald Green for recovery bypass
COLOR_NORMAL_LINK = "rgba(167, 139, 250, 0.45)"
COLOR_DISRUPTED_LINK = "rgba(239, 68, 68, 0.45)"


def get_plot_layout(title: str = "", height: int = 500) -> dict:
    """Standardized charcoal and lavender layout."""
    return dict(
        title=dict(
            text=f"<b>{title}</b>",
            font=dict(color=COLOR_TEXT_MAIN, size=13, family="Inter, sans-serif")
        ),
        paper_bgcolor=COLOR_PRIMARY_BG,
        plot_bgcolor=COLOR_PRIMARY_BG,
        font=dict(color=COLOR_TEXT_MUTED, family="Inter, sans-serif"),
        height=height,
        margin=dict(l=35, r=35, t=45, b=35),
        legend=dict(
            bgcolor="rgba(24, 24, 27, 0.85)",
            bordercolor=COLOR_SECONDARY_GRID,
            borderwidth=1,
            font=dict(color="#DDD6FE", size=10)
        )
    )


def render_actual_simulation_3d(
    run_results: Dict[str, Any],
    show_normal_paths: bool = True,
    show_reroutes: bool = True,
    show_disrupted_links: bool = True,
    selected_node_id: Optional[int] = None,
    height: int = 580
) -> go.Figure:
    """
    Renders an interactive 3D WebGL visualization of the network state AFTER an actual NS-3 simulation:
    - Failed nodes displayed in red 'x' glyph with [FAILED] label
    - Active forwarding paths rendered with intensity proportional to packet count
    - Self-healing alternate recovery routes highlighted in emerald green
    - Hover telemetry displays exact remaining energy, consumed energy, and packet transit counts
    """
    fig = go.Figure()

    topo_data = run_results.get("topology_data") or {}
    nodes_list = topo_data.get("nodes", [])
    if not nodes_list:
        fig.add_annotation(
            text="No topological node data available for this simulation run.",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(size=14, color=COLOR_TEXT_MUTED)
        )
        fig.update_layout(paper_bgcolor=COLOR_PRIMARY_BG, height=height)
        return fig

    node_map = {int(n["id"]): n for n in nodes_list}
    node_energies = run_results.get("node_energies", {})
    failed_ids = set(run_results.get("metrics", {}).get("failed_node_ids", []))
    edge_traversals = run_results.get("edge_traversals", {})

    # Compute bounding volume
    xs = [n["x"] for n in nodes_list]
    ys = [n["y"] for n in nodes_list]
    zs = [n["z"] for n in nodes_list]
    min_x, max_x = min(xs) - 30, max(xs) + 30
    min_y, max_y = min(ys) - 30, max(ys) + 30
    min_z = 0.0
    max_z = max(max(zs) + 20, 100.0)

    # Reference seafloor and surface grids
    grid_xs = [min_x, max_x, max_x, min_x, min_x]
    grid_ys = [min_y, min_y, max_y, max_y, min_y]
    fig.add_trace(go.Scatter3d(
        x=grid_xs, y=grid_ys, z=[min_z]*5,
        mode='lines', line=dict(color='rgba(255, 255, 255, 0.1)', width=1, dash='dot'),
        hoverinfo='none', name='Seafloor (z=0m)', showlegend=False
    ))
    fig.add_trace(go.Scatter3d(
        x=grid_xs, y=grid_ys, z=[max_z]*5,
        mode='lines', line=dict(color='rgba(167, 139, 250, 0.25)', width=1.5, dash='dot'),
        hoverinfo='none', name=f'Surface (z={max_z:.0f}m)', showlegend=False
    ))

    # --- 1. Draw Forwarding Paths from Actual Trace ---
    for (u, v), info in edge_traversals.items():
        if u not in node_map or v not in node_map:
            continue
        nu, nv = node_map[u], node_map[v]
        total_traversals = info["count"]
        recovery_count = info["recovery"]
        is_recovery_link = recovery_count > 0

        # Disrupted link involving failed node
        involves_failure = (u in failed_ids or v in failed_ids)
        if involves_failure and show_disrupted_links:
            fig.add_trace(go.Scatter3d(
                x=[nu["x"], nv["x"]], y=[nu["y"], nv["y"]], z=[nu["z"], nv["z"]],
                mode='lines',
                line=dict(color=COLOR_DISRUPTED_LINK, width=2.5, dash='dash'),
                hoverinfo='text',
                hovertext=f"<b>Disrupted Link</b>: Node {u} ↔ Node {v}<br>Failed node involved; traffic dropped or bypassed",
                name="Disrupted Link",
                showlegend=False
            ))
            continue

        # Alternate recovery route
        if is_recovery_link and show_reroutes:
            fig.add_trace(go.Scatter3d(
                x=[nu["x"], nv["x"]], y=[nu["y"], nv["y"]], z=[nu["z"], nv["z"]],
                mode='lines+markers',
                line=dict(color=COLOR_REROUTE, width=5.5),
                marker=dict(size=4, color=COLOR_REROUTE),
                hoverinfo='text',
                hovertext=f"<b>Self-Healing Alternate Route</b>: Node {u} → Node {v}<br>Recovery Hops: {recovery_count} pkts (Total: {total_traversals})",
                name="Self-Healing Alternate Route",
                showlegend=False
            ))
        elif show_normal_paths:
            # Normal forward path
            line_w = min(max(2.0, total_traversals * 0.25), 5.0)
            fig.add_trace(go.Scatter3d(
                x=[nu["x"], nv["x"]], y=[nu["y"], nv["y"]], z=[nu["z"], nv["z"]],
                mode='lines',
                line=dict(color=COLOR_NORMAL_LINK, width=line_w),
                hoverinfo='text',
                hovertext=f"<b>Acoustic Forwarding Path</b>: Node {u} → Node {v}<br>Traversals: {total_traversals} packets",
                name="Acoustic Forwarding Path",
                showlegend=False
            ))

    # --- 2. Draw Nodes with Actual Remaining Energy and Failure States ---
    for nid, node in node_map.items():
        is_failed = nid in failed_ids
        is_source = node.get("is_source") or node.get("role") == "source" or nid == 100
        is_sink = node.get("is_sink") or node.get("role") == "sink" or nid == 199
        is_selected = (selected_node_id == nid)

        # Energy details
        eng = node_energies.get(nid, {})
        initial_e = eng.get("initial", node.get("initial_energy", 100.0))
        rem_e = eng.get("remaining", initial_e)
        consumed_e = eng.get("consumed", 0.0)
        pct_rem = round(100.0 * rem_e / initial_e, 1) if initial_e > 0 else 0.0

        if is_failed:
            col = COLOR_FAILED
            size = 14
            sym = "x"
            role_label = "FAILED SENSOR"
            status_text = "FAILED / HALTED (Acoustic Transceiver Offline)"
        elif is_source:
            col = COLOR_SOURCE
            size = 12
            sym = "diamond"
            role_label = "SOURCE NODE"
            status_text = "Operational (Data Origin)"
        elif is_sink:
            col = COLOR_SINK
            size = 14
            sym = "square"
            role_label = "SURFACE SINK"
            status_text = "Operational (Surface Sink / Gateway)"
        elif is_selected:
            col = "#FBBF24"
            size = 13
            sym = "circle"
            role_label = "SELECTED SENSOR"
            status_text = "Operational"
        else:
            col = COLOR_SENSOR
            size = 10
            sym = "circle"
            role_label = "ACOUSTIC RELAY"
            status_text = "Operational"

        label_txt = f"Node {nid} ({rem_e:.1f}J)" if not is_failed else f"Node {nid} [FAILED]"
        hover_txt = (
            f"<b>Node {nid} ({role_label})</b><br>"
            f"Coordinates: ({node['x']:.1f}, {node['y']:.1f}, {node['z']:.1f}) m<br>"
            f"Status: {status_text}<br>"
            f"Remaining Battery: <b>{rem_e:.2f} J</b> ({pct_rem}%)<br>"
            f"Consumed Energy: <b>{consumed_e:.2f} J</b><br>"
            f"Initial Energy: {initial_e:.1f} J"
        )

        fig.add_trace(go.Scatter3d(
            x=[node["x"]], y=[node["y"]], z=[node["z"]],
            mode='markers+text',
            marker=dict(
                size=size,
                color=col,
                symbol=sym,
                line=dict(color='#FAFAFA', width=1.5 if is_failed or is_selected else 0.8)
            ),
            text=[label_txt],
            textposition='top center',
            textfont=dict(color=col if is_failed else '#FAFAFA', size=9),
            hoverinfo='text',
            hovertext=hover_txt,
            name=f"Node {nid}",
            showlegend=False
        ))

    layout = get_plot_layout("Actual NS-3 Simulation 3D Topology & Traversed Acoustic Routes", height=height)
    layout['scene'] = dict(
        xaxis=dict(title='X East-West (m)', backgroundcolor=COLOR_PRIMARY_BG, gridcolor=COLOR_SECONDARY_GRID, color=COLOR_TEXT_MUTED),
        yaxis=dict(title='Y North-South (m)', backgroundcolor=COLOR_PRIMARY_BG, gridcolor=COLOR_SECONDARY_GRID, color=COLOR_TEXT_MUTED),
        zaxis=dict(title='Elevation Z (m)', backgroundcolor=COLOR_PRIMARY_BG, gridcolor=COLOR_SECONDARY_GRID, color=COLOR_TEXT_MUTED),
        camera=dict(eye=dict(x=1.7, y=-1.7, z=1.3))
    )
    fig.update_layout(layout)
    return fig


def render_energy_consumption_chart(node_energies: Dict[int, Dict[str, Any]], height: int = 360) -> go.Figure:
    """Renders grouped bar chart of initial, remaining, and consumed energy per node."""
    fig = go.Figure()

    if not node_energies:
        fig.add_annotation(
            text="No per-node energy data available for this run.",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(size=13, color=COLOR_TEXT_MUTED)
        )
        fig.update_layout(paper_bgcolor=COLOR_PRIMARY_BG, height=height)
        return fig

    sorted_nodes = sorted(node_energies.keys())
    labels = [f"Node {nid}" for nid in sorted_nodes]
    rem_vals = [node_energies[nid]["remaining"] for nid in sorted_nodes]
    cons_vals = [node_energies[nid]["consumed"] for nid in sorted_nodes]

    fig.add_trace(go.Bar(
        name='Remaining Battery (J)',
        x=labels, y=rem_vals,
        marker_color='#34D399',
        text=[f"{r:.1f}J" for r in rem_vals],
        textposition='auto',
        textfont=dict(color='#09090B', size=9)
    ))
    fig.add_trace(go.Bar(
        name='Consumed Energy (J)',
        x=labels, y=cons_vals,
        marker_color='#EF4444',
        text=[f"{c:.2f}J" for c in cons_vals],
        textposition='auto',
        textfont=dict(color='#FAFAFA', size=9)
    ))

    layout = get_plot_layout("Node Energy Conservation & Depletion (Joules)", height=height)
    layout.update(
        barmode='stack',
        yaxis=dict(title='Energy (Joules)', range=[0, 115], gridcolor=COLOR_SECONDARY_GRID),
        xaxis=dict(gridcolor=COLOR_SECONDARY_GRID)
    )
    fig.update_layout(layout)
    return fig


def render_packet_latency_chart(delays: List[float], height: int = 340) -> go.Figure:
    """Renders chronological end-to-end packet delay scatter and running average."""
    fig = go.Figure()

    if not delays:
        fig.add_annotation(
            text="No delivered packet delay data available.",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(size=13, color=COLOR_TEXT_MUTED)
        )
        fig.update_layout(paper_bgcolor=COLOR_PRIMARY_BG, height=height)
        return fig

    pkt_indices = list(range(1, len(delays) + 1))
    mean_val = float(np.mean(delays))

    fig.add_trace(go.Scatter(
        x=pkt_indices, y=delays,
        mode='lines+markers',
        line=dict(color='#A78BFA', width=1.5),
        marker=dict(size=6, color='#C4B5FD'),
        name='End-to-End Latency'
    ))

    # Mean reference line
    fig.add_trace(go.Scatter(
        x=[1, len(delays)], y=[mean_val, mean_val],
        mode='lines',
        line=dict(color='#FBBF24', width=2, dash='dash'),
        name=f'Average Delay ({mean_val:.4f}s)'
    ))

    layout = get_plot_layout("End-to-End Packet Latency Progression", height=height)
    layout.update(
        xaxis=dict(title='Delivered Packet Index', gridcolor=COLOR_SECONDARY_GRID),
        yaxis=dict(title='Latency (Seconds)', gridcolor=COLOR_SECONDARY_GRID)
    )
    fig.update_layout(layout)
    return fig


def render_event_breakdown_pie(timeline_events: List[Dict[str, Any]], height: int = 340) -> go.Figure:
    """Renders distribution of simulation physical and RL events."""
    fig = go.Figure()

    if not timeline_events:
        fig.add_annotation(
            text="No timeline event data available.",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(size=13, color=COLOR_TEXT_MUTED)
        )
        fig.update_layout(paper_bgcolor=COLOR_PRIMARY_BG, height=height)
        return fig

    from collections import Counter
    counts = Counter(e["event_type"] for e in timeline_events)
    labels = list(counts.keys())
    values = list(counts.values())

    color_map = {
        "PACKET_TX": "#C4B5FD",
        "PACKET_RX": "#34D399",
        "ACK_FEEDBACK": "#818CF8",
        "TIMEOUT": "#EF4444",
        "NODE_FAILURE": "#DC2626",
        "NODE_BLACKLIST": "#F59E0B",
        "ALTERNATE_ROUTE": "#10B981",
        "Q_UPDATE": "#A78BFA",
        "CANDIDATE_PRUNED": "#6B7280",
    }
    colors = [color_map.get(k, "#A1A1AA") for k in labels]

    fig.add_trace(go.Pie(
        labels=labels, values=values,
        hole=0.45,
        marker=dict(colors=colors, line=dict(color='#18181B', width=2)),
        textinfo='label+percent',
        textfont=dict(size=10)
    ))

    layout = get_plot_layout("Simulation Event Composition", height=height)
    fig.update_layout(layout)
    return fig

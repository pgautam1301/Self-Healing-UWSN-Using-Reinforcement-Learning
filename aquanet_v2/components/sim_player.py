"""
sim_player.py - Real NS-3 Event-Driven Simulation Player for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Step 6 Event-Driven Packet Playback Component

Replays actual simulation events parsed from NS-3 stdout (trace_events.json):
- SOURCE_TX, CANDIDATE_SELECT, ACK_RECV, ACK_TIMEOUT, FAULT_INJECT, FAULT_DETECT, SELF_HEAL_REROUTE, SINK_RX.
Strict Theme Requirement: NO BLUE. Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import json
from typing import Dict, Any, List, Optional


def render_sim_player_html(
    graph_dict: Dict[str, Any],
    routing_data: Optional[Dict[str, Any]] = None,
    events: Optional[List[Dict[str, Any]]] = None,
    sim_duration: float = 60.0,
    auto_play: bool = False,
    canvas_height: int = 650,
    min_time: float = 0.0,
    initial_time: Optional[float] = None,
    preset_failed_nodes: Optional[List[int]] = None,
    preset_failed_links: Optional[List[str]] = None,
    q_start: Optional[Dict[Any, Dict[Any, float]]] = None,
    q_updates: Optional[List[Dict[str, Any]]] = None,
    q_panel_height: int = 0
) -> str:
    """
    Renders an authentic, event-driven animated simulation canvas.
    Playback is driven strictly by parsed NS-3 simulation events from trace_events.json.
    """
    graph_json = json.dumps(graph_dict or {})
    routing_json = json.dumps(routing_data or {})
    events_json = json.dumps(events or [])
    min_t_val = max(0.0, float(min_time or 0.0))
    init_t_val = max(min_t_val, float(initial_time if initial_time is not None else min_t_val))
    preset_fail_nodes_json = json.dumps(list(preset_failed_nodes or []))
    preset_fail_links_json = json.dumps(list(preset_failed_links or []))
    show_q_panel = q_updates is not None
    q_start_json = json.dumps({str(k): {str(n): float(q) for n, q in (v or {}).items()} for k, v in (q_start or {}).items()})
    q_updates_json = json.dumps([
        {"t": float(u["time"]), "n": int(u["node"]), "nb": int(u["neighbor"]), "ev": u.get("event", ""),
         "r": float(u.get("reward", 0.0)), "old": float(u.get("old_q", 0.0)), "q": float(u.get("new_q", 0.0))}
        for u in (q_updates or [])
    ])
    body_height = canvas_height + (q_panel_height if show_q_panel else 0)

    html_code = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="UTF-8">
    <style>
        * {{
            box-sizing: border-box;
            user-select: none;
            -webkit-user-select: none;
            margin: 0;
            padding: 0;
        }}
        input, textarea, select {{
            user-select: text !important;
            -webkit-user-select: text !important;
        }}
        body {{
            background-color: #172923;
            color: #F7F9F6;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            overflow: hidden;
            width: 100%;
            height: {body_height}px;
        }}
        #qPanel {{
            display: {"block" if show_q_panel else "none"};
            height: {max(q_panel_height - 8, 0)}px;
            margin-top: 8px;
            border: 1px solid #3B5A4B;
            border-radius: 12px;
            background: #1C332B;
            padding: 8px 10px;
            overflow-y: auto;
        }}
        #qPanel .qhead {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }}
        #qPanel .qtitle {{ font-size:12px; font-weight:800; color:#C5D86D; letter-spacing:0.3px; }}
        #qPanel .qlast {{ font-size:11px; color:#E5A875; }}
        #qGrid {{ display:flex; flex-wrap:wrap; gap:8px; }}
        .qcard {{ background:#172923; border:1px solid #284438; border-radius:8px; padding:6px 8px; min-width:150px; }}
        .qcard.failed {{ border-color:#D96C63; opacity:0.6; }}
        .qcard h4 {{ font-size:11px; color:#F1F0E8; margin-bottom:4px; }}
        .qrow {{ display:flex; justify-content:space-between; gap:10px; font-size:11px; padding:1px 3px; border-radius:4px; font-variant-numeric: tabular-nums; }}
        .qrow .nb {{ color:#AAB9AA; }}
        .qrow.best .nb {{ color:#C5D86D; font-weight:700; }}
        .qpos {{ color:#C5D86D; }}
        .qneg {{ color:#D96C63; }}
        .qrow.flash {{ background:#3E5E3C; }}
        .qrow.flashneg {{ background:#5A2E2B; }}
        #simContainer {{
            position: relative;
            width: 100%;
            height: {canvas_height}px;
            border: 1px solid #3B5A4B;
            border-radius: 12px;
            background: linear-gradient(180deg, #1C332B 0%, #172923 60%, #11201B 100%);
            overflow: hidden;
            box-shadow: 0 4px 20px rgba(10, 20, 16, 0.5);
            outline: none;
            display: flex;
            flex-direction: column;
        }}
        #simContainer:focus-visible {{
            outline: 2px solid #C5D86D;
            outline-offset: -2px;
        }}
        /* Top HUD Telemetry Bar */
        #hudBar {{
            position: absolute;
            top: 10px;
            left: 10px;
            right: 10px;
            z-index: 20;
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: rgba(40, 68, 56, 0.94);
            backdrop-filter: blur(8px);
            padding: 8px 14px;
            border-radius: 8px;
            border: 1px solid #3B5A4B;
        }}
        .hud-group {{
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        .hud-item {{
            display: flex;
            flex-direction: column;
        }}
        .hud-label {{
            font-size: 10px;
            font-weight: 700;
            color: #8FA89B;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }}
        .hud-val {{
            font-size: 14px;
            font-weight: 800;
            color: #C5D86D;
        }}
        .hud-badge {{
            display: inline-block;
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 0.04em;
            text-transform: uppercase;
        }}
        .badge-normal {{
            background: rgba(197, 216, 109, 0.15);
            color: #C5D86D;
            border: 1px solid #C5D86D;
        }}
        .badge-recovery {{
            background: rgba(229, 168, 117, 0.2);
            color: #E5A875;
            border: 1px solid #E5A875;
        }}
        .badge-failed {{
            background: rgba(217, 108, 99, 0.25);
            color: #D96C63;
            border: 1px solid #D96C63;
        }}
        #tickerText {{
            font-size: 12px;
            font-weight: 600;
            color: #F7F9F6;
            max-width: 460px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            padding: 0 8px;
        }}
        /* SVG Workspace */
        #simSvg {{
            width: 100%;
            flex: 1;
        }}
        /* Link styling */
        .sim-link {{
            stroke: #2E473B;
            stroke-width: 2.2;
            transition: stroke 0.25s ease;
        }}
        .sim-link.primary-path {{
            stroke: #718B68;
            stroke-width: 2.8;
        }}
        .sim-link.recovery-path {{
            stroke: #E5A875;
            stroke-width: 3.5;
            stroke-dasharray: 6 3;
            animation: dash 1s linear infinite;
        }}
        .sim-link.broken-link {{
            stroke: #D96C63;
            stroke-width: 2.5;
            stroke-dasharray: 4 4;
            opacity: 0.6;
        }}
        @keyframes dash {{
            to {{ stroke-dashoffset: -18; }}
        }}
        /* Node Circles */
        .sim-node {{
            stroke-width: 2.5;
            transition: all 0.25s ease;
        }}
        .sim-node.sensor {{
            fill: #1E352C;
            stroke: #718B68;
        }}
        .sim-node.source {{
            fill: #223B2F;
            stroke: #C5D86D;
            stroke-width: 3.5;
        }}
        .sim-node.sink {{
            fill: #34281E;
            stroke: #E5A875;
            stroke-width: 3.5;
        }}
        .sim-node.failed {{
            fill: #3A1E1C !important;
            stroke: #D96C63 !important;
            stroke-width: 4 !important;
            animation: pulse-fail 1.2s infinite ease-in-out;
        }}
        .sim-node.illuminated {{
            stroke: #C5D86D !important;
            filter: drop-shadow(0 0 8px #C5D86D);
        }}
        .sim-node.target-hop {{
            stroke: #C5D86D !important;
            filter: drop-shadow(0 0 6px rgba(197, 216, 109, 0.7));
        }}
        .sim-node.recovering {{
            stroke: #E5A875 !important;
            filter: drop-shadow(0 0 8px #E5A875);
        }}
        @keyframes pulse-fail {{
            0% {{ stroke-opacity: 1; }}
            50% {{ stroke-opacity: 0.35; }}
            100% {{ stroke-opacity: 1; }}
        }}
        /* Dynamic Packet Pulse */
        .packet-pulse {{
            fill: #C5D86D;
            filter: drop-shadow(0 0 6px #C5D86D);
            pointer-events: none;
        }}
        .packet-pulse.recovery {{
            fill: #E5A875;
            filter: drop-shadow(0 0 6px #E5A875);
        }}
        .packet-wave {{
            fill: none;
            stroke: #C5D86D;
            stroke-width: 1.5;
            opacity: 0.8;
            pointer-events: none;
            animation: wave-expand 0.8s ease-out infinite;
        }}
        .ack-wave {{
            fill: none;
            stroke: #C5D86D;
            stroke-width: 2.0;
            opacity: 0.9;
            pointer-events: none;
            animation: wave-expand 0.6s ease-out 1;
        }}
        .timeout-wave {{
            fill: none;
            stroke: #D96C63;
            stroke-width: 2.5;
            opacity: 0.9;
            pointer-events: none;
            animation: wave-expand 0.9s ease-out 1;
        }}
        @keyframes wave-expand {{
            0% {{ r: 6; opacity: 0.9; }}
            100% {{ r: 28; opacity: 0; }}
        }}
        .node-text {{
            fill: #F7F9F6;
            font-size: 11px;
            font-weight: 700;
            text-anchor: middle;
            dominant-baseline: central;
            pointer-events: none;
        }}
        .packet-label {{
            fill: #C5D86D;
            font-size: 9px;
            font-weight: 700;
            text-anchor: middle;
            pointer-events: none;
        }}
        .packet-label.recovery {{
            fill: #E5A875;
        }}
        /* Bottom Control Panel & Timeline Scrubber */
        #bottomPanel {{
            position: relative;
            z-index: 20;
            background: rgba(40, 68, 56, 0.96);
            backdrop-filter: blur(8px);
            padding: 8px 14px 10px 14px;
            border-top: 1px solid #3B5A4B;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }}
        /* Scrubber Row */
        .scrubber-row {{
            display: flex;
            align-items: center;
            gap: 10px;
            width: 100%;
        }}
        .time-slider {{
            flex: 1;
            -webkit-appearance: none;
            appearance: none;
            height: 6px;
            border-radius: 3px;
            background: #172923;
            border: 1px solid #3B5A4B;
            outline: none;
            cursor: pointer;
        }}
        .time-slider::-webkit-slider-thumb {{
            -webkit-appearance: none;
            appearance: none;
            width: 14px;
            height: 14px;
            border-radius: 50%;
            background: #C5D86D;
            border: 2px solid #172923;
            cursor: pointer;
            box-shadow: 0 0 4px rgba(0,0,0,0.5);
            transition: transform 0.1s ease;
        }}
        .time-slider::-webkit-slider-thumb:hover {{
            transform: scale(1.2);
        }}
        .scrubber-time {{
            font-size: 11px;
            font-weight: 700;
            color: #C5D86D;
            min-width: 45px;
            text-align: right;
            font-variant-numeric: tabular-nums;
        }}
        /* Buttons Row */
        .controls-row {{
            display: flex;
            align-items: center;
            justify-content: space-between;
        }}
        .ctrl-btn {{
            background: #1E352C;
            color: #F7F9F6;
            border: 1px solid #3B5A4B;
            padding: 5px 12px;
            border-radius: 6px;
            font-size: 11px;
            font-weight: 700;
            cursor: pointer;
            transition: all 0.15s ease;
            outline: none;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }}
        .ctrl-btn:hover {{
            background: #345244;
            border-color: #C5D86D;
            color: #C5D86D;
        }}
        .ctrl-btn.active {{
            background: #C5D86D;
            color: #172923;
            border-color: #C5D86D;
        }}
        .speed-pill {{
            padding: 3px 7px;
            font-size: 10px;
            font-weight: 700;
            border-radius: 4px;
            cursor: pointer;
            border: 1px solid #3B5A4B;
            background: #1E352C;
            color: #8FA89B;
            outline: none;
        }}
        .speed-pill.selected {{
            background: #C5D86D;
            color: #172923;
            border-color: #C5D86D;
        }}
        /* Integrated Event Drawer */
        #eventDrawer {{
            position: absolute;
            right: 10px;
            top: 54px;
            bottom: 80px;
            width: 280px;
            z-index: 25;
            background: rgba(23, 41, 35, 0.95);
            border: 1px solid #3B5A4B;
            border-radius: 8px;
            padding: 8px;
            display: flex;
            flex-direction: column;
            box-shadow: -4px 0 16px rgba(0,0,0,0.5);
            transition: transform 0.25s ease;
        }}
        #eventDrawer.collapsed {{
            transform: translateX(300px);
            pointer-events: none;
        }}
        .drawer-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding-bottom: 6px;
            border-bottom: 1px solid #3B5A4B;
            margin-bottom: 6px;
        }}
        .drawer-title {{
            font-size: 11px;
            font-weight: 700;
            color: #C5D86D;
            text-transform: uppercase;
        }}
        .drawer-close {{
            background: none;
            border: none;
            color: #8FA89B;
            font-size: 12px;
            cursor: pointer;
            font-weight: 700;
        }}
        .event-list {{
            flex: 1;
            overflow-y: auto;
            overflow-x: hidden;
            display: flex;
            flex-direction: column;
            gap: 4px;
        }}
        .event-item {{
            padding: 4px 6px;
            border-radius: 4px;
            background: #1E352C;
            border: 1px solid transparent;
            font-size: 10px;
            cursor: pointer;
            transition: all 0.15s ease;
        }}
        .event-item:hover {{
            border-color: #C5D86D;
            background: #284438;
        }}
        .event-item.active-event {{
            border-color: #C5D86D;
            background: rgba(197, 216, 109, 0.15);
        }}
        .event-time {{
            font-weight: 700;
            color: #C5D86D;
            margin-right: 4px;
        }}
        .event-badge {{
            display: inline-block;
            font-size: 9px;
            padding: 1px 4px;
            border-radius: 3px;
            font-weight: 700;
        }}
        .eb-rx {{ background: #284438; color: #C5D86D; }}
        .eb-tx {{ background: #284438; color: #8FA89B; }}
        .eb-fail {{ background: #3A1E1C; color: #D96C63; }}
        .eb-detour {{ background: #34281E; color: #E5A875; }}
        .eb-ack {{ background: #1E352C; color: #C5D86D; }}
        .event-desc {{
            color: #F7F9F6;
            margin-top: 2px;
            line-height: 1.25;
            word-break: break-word;
        }}
        /* Data Provenance Notice Footer */
        .prov-note {{
            font-size: 9px;
            color: #8FA89B;
            padding-top: 2px;
            border-top: 1px solid #284438;
        }}
    </style>
    </head>
    <body>
    <div id="simContainer" tabindex="0" role="region" aria-label="Authentic Acoustic Simulation Canvas">
        <!-- Top HUD Bar -->
        <div id="hudBar">
            <div class="hud-group">
                <div class="hud-item">
                    <span class="hud-label">Sim Time</span>
                    <span class="hud-val" id="timeReadout">0.0s</span>
                </div>
                <div class="hud-item">
                    <span class="hud-label">Routing State</span>
                    <span id="modeBadge" class="hud-badge badge-normal">PRIMARY ROUTE</span>
                </div>
            </div>

            <div id="tickerText">Initializing authentic NS-3 trace environment...</div>

            <div class="hud-group">
                <div class="hud-item">
                    <span class="hud-label">Packets sent</span>
                    <span class="hud-val" id="txCount">0</span>
                </div>
                <div class="hud-item">
                    <span class="hud-label">Packets received</span>
                    <span class="hud-val" id="rxCount">0</span>
                </div>
                <div class="hud-item">
                    <span class="hud-label">Delivered %</span>
                    <span class="hud-val" id="pdrReadout">100%</span>
                </div>
                <button class="ctrl-btn" id="btnToggleDrawer" style="padding:4px 8px; font-size:10px;">
                    Trace Events
                </button>
            </div>
        </div>

        <!-- SVG Visual Workspace -->
        <svg id="simSvg">
            <g id="simLinksLayer"></g>
            <g id="simNodesLayer"></g>
            <g id="simPacketsLayer"></g>
        </svg>

        <!-- Interactive Event Log Drawer -->
        <div id="eventDrawer" class="collapsed">
            <div class="drawer-header">
                <span class="drawer-title" id="drawerTitle">Event Trace (0)</span>
                <button class="drawer-close" id="btnCloseDrawer">✕</button>
            </div>
            <div class="event-list" id="eventListContainer"></div>
        </div>

        <!-- Bottom Controls & Timeline Scrubber Bar -->
        <div id="bottomPanel">
            <div class="scrubber-row">
                <span class="hud-label" style="min-width:32px;">TIME:</span>
                <input type="range" class="time-slider" id="timeScrubber" min="0" max="{sim_duration}" step="0.1" value="0">
                <span class="scrubber-time" id="scrubberTime">0.0s</span>
                <span style="font-size:10px; color:#8FA89B;">/ {sim_duration:.0f}s</span>
            </div>

            <div class="controls-row">
                <div class="hud-group">
                    <button class="ctrl-btn" id="btnPlayPause">▶ Play</button>
                    <button class="ctrl-btn" id="btnStepBack" title="Jump to previous event">⏮ Prev</button>
                    <button class="ctrl-btn" id="btnStepNext" title="Jump to next event">⏭ Next</button>
                    <button class="ctrl-btn" id="btnRestart" title="Reset to start">↺ Reset</button>
                </div>

                <div class="hud-group">
                    <span class="hud-label">Speed:</span>
                    <span class="speed-pill" data-speed="0.5">0.5x</span>
                    <span class="speed-pill selected" data-speed="1.0">1x</span>
                    <span class="speed-pill" data-speed="2.0">2x</span>
                    <span class="speed-pill" data-speed="5.0">5x</span>
                </div>
            </div>

            <div class="prov-note">
                <strong>Data Provenance Notice:</strong> Playback is strictly driven by authentic NS-3 stdout events. 
                Packet paths represent logged <code>[RL-CANDIDATE-SELECT]</code> routing decisions; unlogged physical MAC contention and acoustic backoffs are not inferred.
            </div>
        </div>
    </div>

    <div id="qPanel">
        <div class="qhead">
            <span class="qtitle">LIVE Q-TABLE OF EVERY NODE &mdash; Q(node &rarr; next hop), higher = better next hop &nbsp;&#9733; = current best</span>
            <span class="qlast" id="qLast">Play the simulation to watch the agent learn.</span>
        </div>
        <div id="qGrid"></div>
    </div>

    <script>
    // 1. Data Ingestion from Step 5
    const graph = {graph_json};
    const routing = {routing_json};
    const rawEvents = {events_json};
    const presetFailedNodes = new Set({preset_fail_nodes_json});
    const presetFailedLinks = new Set({preset_fail_links_json});

    // Sort events deterministically by timestamp
    const events = (rawEvents || []).slice().sort((a, b) => a.time - b.time);

    // DOM Elements
    const simSvg = document.getElementById("simSvg");
    // Fit the whole network into the drawing area: the view box is the nodes' bounding box (+ room for labels),
    // never smaller than a normal canvas, so small networks are not blown up and big ones are not cut off.
    (function fitNetworkToView() {{
        const ns = (graph && graph.nodes) || [];
        if (!ns.length) return;
        const pad = 45;
        let minX = Math.min(...ns.map(n => n.x)) - pad, maxX = Math.max(...ns.map(n => n.x)) + pad;
        let minY = Math.min(...ns.map(n => n.y)) - pad, maxY = Math.max(...ns.map(n => n.y)) + pad + 15;
        const minW = 760, minH = 380;
        if (maxX - minX < minW) {{ const c = (minX + maxX) / 2; minX = c - minW / 2; maxX = c + minW / 2; }}
        if (maxY - minY < minH) {{ const c = (minY + maxY) / 2; minY = c - minH / 2; maxY = c + minH / 2; }}
        // the HUD bar (sim time, packets) floats over the top of the drawing: keep that strip free of nodes
        const svgPx = Math.max(200, simSvg.getBoundingClientRect().height || 430);
        const hudPx = 70;
        minY -= (maxY - minY) * hudPx / Math.max(1, svgPx - hudPx);
        simSvg.setAttribute("viewBox", `${{minX}} ${{minY}} ${{maxX - minX}} ${{maxY - minY}}`);
        simSvg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    }})();
    const linksLayer = document.getElementById("simLinksLayer");
    const nodesLayer = document.getElementById("simNodesLayer");
    const packetsLayer = document.getElementById("simPacketsLayer");

    const timeReadout = document.getElementById("timeReadout");
    const scrubberTime = document.getElementById("scrubberTime");
    const timeScrubber = document.getElementById("timeScrubber");
    const modeBadge = document.getElementById("modeBadge");
    const tickerText = document.getElementById("tickerText");
    const txCount = document.getElementById("txCount");
    const rxCount = document.getElementById("rxCount");
    const pdrReadout = document.getElementById("pdrReadout");
    const btnPlayPause = document.getElementById("btnPlayPause");
    const btnRestart = document.getElementById("btnRestart");
    const btnStepBack = document.getElementById("btnStepBack");
    const btnStepNext = document.getElementById("btnStepNext");
    const speedPills = document.querySelectorAll(".speed-pill");
    const btnToggleDrawer = document.getElementById("btnToggleDrawer");
    const btnCloseDrawer = document.getElementById("btnCloseDrawer");
    const eventDrawer = document.getElementById("eventDrawer");
    const eventListContainer = document.getElementById("eventListContainer");
    const drawerTitle = document.getElementById("drawerTitle");

    // Playback State Variables
    let isPlaying = false;
    const minSimTime = {min_t_val};
    let simTime = {init_t_val};
    let simSpeed = 1.0;
    let lastTimestamp = null;
    let animFrame = null;

    // Simulation boundary: duration or last event time + 3.0s
    const maxSimDuration = Math.max({sim_duration}, events.length > 0 ? (events[events.length - 1].time + 3.0) : {sim_duration}, minSimTime + 1.0);
    timeScrubber.min = minSimTime.toFixed(1);
    timeScrubber.max = maxSimDuration.toFixed(1);
    timeScrubber.value = simTime.toFixed(1);

    // Build Node Map for fast lookup & ID mapping
    const nodeMap = new Map();
    (graph.nodes || []).forEach(n => {{
        nodeMap.set(n.id, n);
        nodeMap.set(String(n.id), n);
    }});

    // Identify Source and Sink Nodes
    const sourceNode = (graph.nodes || []).find(n => n.role === "source") || (graph.nodes || [])[0];
    const sinkNode = (graph.nodes || []).find(n => n.role === "sink") || (graph.nodes || [])[(graph.nodes || []).length - 1];

    // Failure and Reroute tracking
    const faultEvents = events.filter(e => e.event_type === "FAULT_INJECT");
    const rerouteEvents = events.filter(e => e.event_type === "SELF_HEAL_REROUTE");
    const initialFaultTime = faultEvents.length > 0 ? faultEvents[0].time : -1.0;

    drawerTitle.textContent = `Trace Events (${{events.length}})`;

    // 2. Populate Event Drawer
    function populateEventDrawer() {{
        eventListContainer.innerHTML = "";
        if (events.length === 0) {{
            eventListContainer.innerHTML = "<div style='color:#8FA89B; font-size:10px; padding:8px;'>No trace events present for this run.</div>";
            return;
        }}

        events.forEach((ev, idx) => {{
            const div = document.createElement("div");
            div.className = "event-item";
            div.id = `ev-item-${{idx}}`;

            let badgeClass = "eb-tx";
            let shortType = ev.event_type;
            if (ev.event_type === "SINK_RX") {{ badgeClass = "eb-rx"; shortType = "DELIVERY"; }}
            else if (ev.event_type === "SOURCE_TX") {{ badgeClass = "eb-tx"; shortType = "SENT"; }}
            else if (ev.event_type === "FAULT_INJECT") {{ badgeClass = "eb-fail"; shortType = "FAULT"; }}
            else if (ev.event_type === "FAULT_DETECT") {{ badgeClass = "eb-fail"; shortType = "DETECT"; }}
            else if (ev.event_type === "SELF_HEAL_REROUTE") {{ badgeClass = "eb-detour"; shortType = "DETOUR"; }}
            else if (ev.event_type === "ACK_TIMEOUT") {{ badgeClass = "eb-fail"; shortType = "TIMEOUT"; }}
            else if (ev.event_type === "ACK_RECV") {{ badgeClass = "eb-ack"; shortType = "ACK"; }}
            else if (ev.event_type === "CANDIDATE_SELECT") {{ badgeClass = "eb-ack"; shortType = "DECISION"; }}
            else if (ev.event_type === "RL_UPDATE") {{ badgeClass = "eb-detour"; shortType = "LEARN"; }}

            div.innerHTML = `
                <div>
                    <span class="event-time">${{ev.time.toFixed(2)}}s</span>
                    <span class="event-badge ${{badgeClass}}">${{shortType}}</span>
                </div>
                <div class="event-desc">${{ev.details || ev.event_type}}</div>
            `;

            div.addEventListener("click", () => {{
                seekToTime(ev.time);
                pause();
            }});

            eventListContainer.appendChild(div);
        }});
    }}

    // 3. Render Base Topology
    function renderBaseTopology(activeFaultNodes, activeReroutes) {{
        linksLayer.innerHTML = "";
        nodesLayer.innerHTML = "";

        // Render Links
        (graph.links || []).forEach(link => {{
            const n1 = nodeMap.get(link.source_id);
            const n2 = nodeMap.get(link.target_id);
            if (!n1 || !n2) return;

            const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
            line.setAttribute("x1", n1.x);
            line.setAttribute("y1", n1.y);
            line.setAttribute("x2", n2.x);
            line.setAttribute("y2", n2.y);
            line.setAttribute("id", `link-${{link.id}}`);

            let cls = "sim-link";

            // Check if link connects to a currently failed node or is in preset failed links
            const revId = `${{link.target_id}}-${{link.source_id}}`;
            const isBroken = activeFaultNodes.has(link.source_id) || activeFaultNodes.has(link.target_id) || presetFailedLinks.has(link.id) || presetFailedLinks.has(revId);

            // Check if this link is an active reroute bypass or part of observed recovery_path
            const isRerouteLink = activeReroutes.some(r =>
                (r.node_id === link.source_id && r.next_hop === link.target_id) ||
                (r.node_id === link.target_id && r.next_hop === link.source_id)
            ) || (activeFaultNodes.size > 0 && routing && routing.recovery_path && routing.recovery_path.length >= 2
                  && isLinkInPath(link, routing.recovery_path));  // detour only after the failure has happened

            if (isBroken) {{
                cls += " broken-link";
            }} else if (isRerouteLink) {{
                cls += " recovery-path";
            }} else if (routing && routing.primary_path && isLinkInPath(link, routing.primary_path)) {{
                cls += " primary-path";
            }}

            line.setAttribute("class", cls);
            linksLayer.appendChild(line);
        }});

        // Render Nodes
        (graph.nodes || []).forEach(node => {{
            const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
            g.setAttribute("id", `node-g-${{node.id}}`);

            const isFail = activeFaultNodes.has(node.id);
            const radius = (node.role === "source" || node.role === "sink") ? 22 : 18;

            const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
            circle.setAttribute("cx", node.x);
            circle.setAttribute("cy", node.y);
            circle.setAttribute("r", radius);
            circle.setAttribute("id", `circle-${{node.id}}`);

            let roleClass = node.role;
            if (isFail) roleClass = "failed";
            circle.setAttribute("class", `sim-node ${{roleClass}}`);
            g.appendChild(circle);

            const txt = document.createElementNS("http://www.w3.org/2000/svg", "text");
            txt.setAttribute("x", node.x);
            txt.setAttribute("y", node.y);
            txt.setAttribute("class", "node-text");
            txt.textContent = isFail ? "FAIL" : node.id;
            g.appendChild(txt);

            nodesLayer.appendChild(g);
        }});
    }}

    function isLinkInPath(link, path) {{
        for (let i = 0; i < path.length - 1; i++) {{
            const u = path[i];
            const v = path[i+1];
            if ((link.source_id === u && link.target_id === v) || (link.source_id === v && link.target_id === u)) {{
                return true;
            }}
        }}
        return false;
    }}

    // 4. Main Event-Driven Update Step
    function updateSimulation(dt) {{
        simTime += dt * simSpeed;
        if (simTime > maxSimDuration) {{
            simTime = maxSimDuration;
            pause();
            tickerText.textContent = "Simulation trace playback completed.";
        }}

        // Update Slider and Time Display
        timeReadout.textContent = simTime.toFixed(1) + "s";
        scrubberTime.textContent = simTime.toFixed(1) + "s";
        timeScrubber.value = simTime.toFixed(1);

        // Identify currently active failure events at simTime
        const activeFaultNodes = new Set(presetFailedNodes);
        faultEvents.forEach(fe => {{
            if (simTime >= fe.time) {{
                activeFaultNodes.add(fe.node_id);
            }}
        }});

        // Identify active reroute decisions
        const activeReroutes = [];
        rerouteEvents.forEach(re => {{
            if (simTime >= re.time) {{
                activeReroutes.push(re);
            }}
        }});

        // Update Routing State Badge
        if (activeReroutes.length > 0) {{
            modeBadge.className = "hud-badge badge-recovery";
            modeBadge.textContent = "SELF-HEALING DETOUR";
        }} else if (activeFaultNodes.size > 0) {{
            modeBadge.className = "hud-badge badge-failed";
            modeBadge.textContent = "FAULT ACTIVE (TIMEOUTS)";
        }} else {{
            modeBadge.className = "hud-badge badge-normal";
            modeBadge.textContent = "PRIMARY ROUTE";
        }}

        // Redraw Topology according to current state
        renderBaseTopology(activeFaultNodes, activeReroutes);

        // Clear dynamic packet overlay layer
        packetsLayer.innerHTML = "";

        // Aggregate Telemetry from Real Events up to simTime
        let tx = 0;
        let rx = 0;
        let latestTicker = "";
        let activeEventIdx = -1;

        // Process all events up to simTime
        events.forEach((ev, idx) => {{
            if (ev.time <= simTime) {{
                activeEventIdx = idx;

                if (ev.event_type === "SOURCE_TX") {{
                    tx++;
                }} else if (ev.event_type === "SINK_RX") {{
                    rx++;
                }}

                // Active message in the ticker for events that occurred recently (within 2.0s)
                if (simTime - ev.time < 2.0) {{
                    latestTicker = ev.details || `${{ev.event_type}} at Node ${{ev.node_id}}`;
                }}
            }}

            // Visual Packet Movement for CANDIDATE_SELECT routing decisions:
            // When an actual forwarding candidate selection was logged at ev.time,
            // render the packet moving from ev.node_id to ev.next_hop during the acoustic transit window.
            if (ev.event_type === "CANDIDATE_SELECT") {{
                const transitDuration = 1.2; // Visual acoustic hop window
                const elapsed = simTime - ev.time;

                if (elapsed >= 0.0 && elapsed <= transitDuration) {{
                    const uNode = nodeMap.get(ev.node_id) || sourceNode;
                    const vNode = nodeMap.get(ev.next_hop) || sinkNode;

                    if (uNode && vNode) {{
                        const alpha = Math.min(1.0, elapsed / transitDuration);
                        const curX = uNode.x + (vNode.x - uNode.x) * alpha;
                        const curY = uNode.y + (vNode.y - uNode.y) * alpha;

                        const isDetour = ev.mode === "RECOVERY" || activeReroutes.some(r => r.packet_uid === ev.packet_uid);

                        // Packet Pulse
                        const pulse = document.createElementNS("http://www.w3.org/2000/svg", "circle");
                        pulse.setAttribute("cx", curX);
                        pulse.setAttribute("cy", curY);
                        pulse.setAttribute("r", 6);
                        pulse.setAttribute("class", `packet-pulse ${{isDetour ? "recovery" : ""}}`);
                        packetsLayer.appendChild(pulse);

                        // Ripple Wave
                        const wave = document.createElementNS("http://www.w3.org/2000/svg", "circle");
                        wave.setAttribute("cx", curX);
                        wave.setAttribute("cy", curY);
                        wave.setAttribute("class", "packet-wave");
                        packetsLayer.appendChild(wave);

                        // Hover Label
                        const lbl = document.createElementNS("http://www.w3.org/2000/svg", "text");
                        lbl.setAttribute("x", curX);
                        lbl.setAttribute("y", curY - 10);
                        lbl.setAttribute("class", `packet-label ${{isDetour ? "recovery" : ""}}`);
                        lbl.textContent = `Pkt #${{ev.packet_uid}} (-> ${{ev.next_hop}})`;
                        packetsLayer.appendChild(lbl);

                        // Highlight active hops
                        highlightNode(ev.node_id, "illuminated");
                        highlightNode(ev.next_hop, "target-hop");
                    }}
                }}
            }}

            // Visual ACK confirmation wave
            if (ev.event_type === "ACK_RECV" && (simTime - ev.time >= 0 && simTime - ev.time < 0.6)) {{
                const aNode = nodeMap.get(ev.node_id);
                if (aNode) {{
                    const ackCircle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
                    ackCircle.setAttribute("cx", aNode.x);
                    ackCircle.setAttribute("cy", aNode.y);
                    ackCircle.setAttribute("class", "ack-wave");
                    packetsLayer.appendChild(ackCircle);
                }}
            }}

            // Visual ACK Timeout warning wave
            if (ev.event_type === "ACK_TIMEOUT" && (simTime - ev.time >= 0 && simTime - ev.time < 0.8)) {{
                const toNode = nodeMap.get(ev.node_id);
                if (toNode) {{
                    const toCircle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
                    toCircle.setAttribute("cx", toNode.x);
                    toCircle.setAttribute("cy", toNode.y);
                    toCircle.setAttribute("class", "timeout-wave");
                    packetsLayer.appendChild(toCircle);
                }}
            }}
        }});

        txCount.textContent = tx;
        rxCount.textContent = rx;
        const currentPdr = tx > 0 ? ((rx / tx) * 100).toFixed(0) : 100;
        pdrReadout.textContent = currentPdr + "%";

        if (latestTicker) {{
            tickerText.textContent = latestTicker;
        }} else if (events.length === 0) {{
            tickerText.textContent = "No NS-3 simulation events loaded. Click ▶ Run NS-3 Simulation above to execute and animate.";
        }} else if (simTime === 0.0) {{
            tickerText.textContent = "Ready. Click Play or scrub the timeline to observe acoustic forwarding.";
        }}

        // Synchronize Active Event in Event Drawer
        highlightDrawerEvent(activeEventIdx);
        renderQPanel();
    }}

    // ---------------- Live Q-table panel ----------------
    const qStart = {q_start_json};
    const qUpdates = ({q_updates_json}).sort((a, b) => a.t - b.t);
    const showQ = {str(show_q_panel).lower()};
    const qGrid = document.getElementById("qGrid");
    const qLast = document.getElementById("qLast");
    const evText = {{"ACK": "ACK received", "SINK_DELIVERED": "delivered to sink", "TIMEOUT": "NO reply (timeout)"}};
    let lastQRenderKey = "";
    function renderQPanel() {{
        if (!showQ) return;
        const q = {{}};
        Object.keys(qStart).forEach(n => {{ q[n] = Object.assign({{}}, qStart[n]); }});
        (graph.nodes || []).forEach(n => {{ if (!q[String(n.id)]) q[String(n.id)] = {{}}; }});
        let last = null;
        let idx = 0;
        for (; idx < qUpdates.length && qUpdates[idx].t <= simTime; idx++) {{
            const u = qUpdates[idx];
            const key = String(u.n);
            if (!q[key]) q[key] = {{}};
            q[key][String(u.nb)] = u.q;
            last = u;
        }}
        const failedNow = new Set();
        events.forEach(e => {{ if (e.event_type === "FAULT_INJECT" && e.time <= simTime && e.node_id !== undefined) failedNow.add(String(e.node_id)); }});
        presetFailedNodes.forEach(n => failedNow.add(String(n)));
        const renderKey = idx + "|" + Array.from(failedNow).join(",");
        if (renderKey === lastQRenderKey) return;
        lastQRenderKey = renderKey;
        const recent = qUpdates.filter(u => u.t <= simTime && simTime - u.t < 1.2);
        const flashSet = new Map(recent.map(u => [u.n + ">" + u.nb, u.q < u.old ? "flashneg" : "flash"]));
        const ids = (graph.nodes || []).filter(n => n.role !== "sink").map(n => String(n.id));
        let html = "";
        ids.forEach(nid => {{
            const row = q[nid] || {{}};
            const nbs = Object.keys(row).sort((a, b) => Number(a) - Number(b));
            let best = null;
            nbs.forEach(nb => {{ if (!failedNow.has(nb) && (best === null || row[nb] > row[best])) best = nb; }});
            const nm = nodeMap.get(nid);
            html += `<div class="qcard${{failedNow.has(nid) ? " failed" : ""}}"><h4>Node ${{nid}}${{nm && nm.role === "source" ? " (source)" : ""}}${{failedNow.has(nid) ? " &mdash; FAILED" : ""}}</h4>`;
            if (nbs.length === 0) {{
                html += `<div class="qrow"><span class="nb">not learned yet</span><span>0.00</span></div>`;
            }}
            nbs.forEach(nb => {{
                const v = row[nb];
                const fl = flashSet.get(nid + ">" + nb) || "";
                html += `<div class="qrow ${{nb === best ? "best" : ""}} ${{fl}}"><span class="nb">&rarr; ${{nb}}${{nb === best ? " &#9733;" : ""}}${{failedNow.has(nb) ? " (failed)" : ""}}</span><span class="${{v >= 0 ? "qpos" : "qneg"}}">${{v.toFixed(2)}}</span></div>`;
            }});
            html += `</div>`;
        }});
        qGrid.innerHTML = html;
        if (last) {{
            qLast.textContent = `t=${{last.t.toFixed(2)}}s  Node ${{last.n}} → ${{last.nb}}: ${{evText[last.ev] || last.ev}}, reward ${{last.r >= 0 ? "+" : ""}}${{last.r.toFixed(1)}}, Q ${{last.old.toFixed(2)}} → ${{last.q.toFixed(2)}}`;
        }} else {{
            qLast.textContent = Object.keys(qStart).length ? "Starting from the trained agent's Q-values." : "Untrained agent: all Q-values start at 0.";
        }}
    }}

    function highlightNode(nodeId, className) {{
        const c = document.getElementById(`circle-${{nodeId}}`);
        if (c && !c.classList.contains("failed")) {{
            c.classList.add(className);
        }}
    }}

    function highlightDrawerEvent(activeIdx) {{
        document.querySelectorAll(".event-item").forEach(item => item.classList.remove("active-event"));
        if (activeIdx >= 0) {{
            const activeEl = document.getElementById(`ev-item-${{activeIdx}}`);
            if (activeEl) {{
                activeEl.classList.add("active-event");
                // Only scroll if drawer is open
                if (!eventDrawer.classList.contains("collapsed")) {{
                    activeEl.scrollIntoView({{ block: "nearest", behavior: "smooth" }});
                }}
            }}
        }}
    }}

    function seekToTime(targetTime) {{
        simTime = Math.max(minSimTime, Math.min(maxSimDuration, targetTime));
        timeScrubber.value = simTime.toFixed(1);
        lastTimestamp = null;
        updateSimulation(0);
    }}

    // 5. Animation Loop
    function simLoop(timestamp) {{
        if (!lastTimestamp) lastTimestamp = timestamp;
        const dt = (timestamp - lastTimestamp) / 1000;
        lastTimestamp = timestamp;

        if (isPlaying) {{
            updateSimulation(dt);
            animFrame = requestAnimationFrame(simLoop);
        }}
    }}

    function play() {{
        isPlaying = true;
        btnPlayPause.textContent = "⏸ Pause";
        btnPlayPause.classList.add("active");
        lastTimestamp = null;
        animFrame = requestAnimationFrame(simLoop);
    }}

    function pause() {{
        isPlaying = false;
        btnPlayPause.textContent = "▶ Resume";
        btnPlayPause.classList.remove("active");
        if (animFrame) cancelAnimationFrame(animFrame);
    }}

    function restart() {{
        pause();
        seekToTime(minSimTime);
        btnPlayPause.textContent = "▶ Play";
        tickerText.textContent = `Simulation reset to t = ${{minSimTime.toFixed(1)}}s. Ready to play.`;
    }}

    // Step to previous event
    function stepBack() {{
        pause();
        const prev = events.slice().reverse().find(e => e.time < simTime - 0.08);
        if (prev) {{
            seekToTime(prev.time);
        }} else {{
            seekToTime(minSimTime);
        }}
    }}

    // Step to next event
    function stepNext() {{
        pause();
        const next = events.find(e => e.time > simTime + 0.08);
        if (next) {{
            seekToTime(next.time);
        }} else {{
            seekToTime(maxSimDuration);
        }}
    }}

    // Event Listeners
    btnPlayPause.addEventListener("click", () => {{
        if (isPlaying) pause();
        else play();
    }});

    btnRestart.addEventListener("click", restart);
    btnStepBack.addEventListener("click", stepBack);
    btnStepNext.addEventListener("click", stepNext);

    timeScrubber.addEventListener("input", (e) => {{
        seekToTime(parseFloat(e.target.value));
    }});

    speedPills.forEach(pill => {{
        pill.addEventListener("click", () => {{
            speedPills.forEach(p => p.classList.remove("selected"));
            pill.classList.add("selected");
            simSpeed = parseFloat(pill.getAttribute("data-speed"));
        }});
    }});

    btnToggleDrawer.addEventListener("click", () => {{
        eventDrawer.classList.toggle("collapsed");
    }});

    btnCloseDrawer.addEventListener("click", () => {{
        eventDrawer.classList.add("collapsed");
    }});

    // Focus on Canvas Click
    document.getElementById("simSvg").addEventListener("click", () => {{
        document.getElementById("simContainer").focus();
    }});

    // Keyboard Shortcuts
    window.addEventListener("keydown", (e) => {{
        const activeEl = document.activeElement;
        if (activeEl && (activeEl.tagName === "INPUT" || activeEl.tagName === "TEXTAREA" || activeEl.isContentEditable || activeEl.tagName === "SELECT")) {{
            return;
        }}

        if (e.key === " " || e.code === "Space") {{
            e.preventDefault();
            btnPlayPause.click();
        }} else if ((e.key === "r" || e.key === "R") && !e.ctrlKey && !e.metaKey && !e.altKey) {{
            e.preventDefault();
            btnRestart.click();
        }} else if (e.key === "ArrowLeft") {{
            e.preventDefault();
            btnStepBack.click();
        }} else if (e.key === "ArrowRight") {{
            e.preventDefault();
            btnStepNext.click();
        }} else if (e.key === "1") {{
            e.preventDefault();
            speedPills[0].click();
        }} else if (e.key === "2") {{
            e.preventDefault();
            speedPills[1].click();
        }} else if (e.key === "3") {{
            e.preventDefault();
            speedPills[2].click();
        }} else if (e.key === "4") {{
            e.preventDefault();
            speedPills[3].click();
        }} else if (e.key === "Escape") {{
            if (!eventDrawer.classList.contains("collapsed")) {{
                eventDrawer.classList.add("collapsed");
            }} else if (isPlaying) {{
                pause();
            }}
        }}
    }});

    // Initialize
    populateEventDrawer();
    renderBaseTopology(new Set(), []);
    updateSimulation(0);

    if ({str(auto_play).lower()}) {{
        setTimeout(() => {{ play(); }}, 350);
    }}
    </script>
    </body>
    </html>
    """
    return html_code

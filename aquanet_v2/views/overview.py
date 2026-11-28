"""
overview.py - Project Overview and Animated Conceptual Flow for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks
Strict Palette: Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import streamlit as st
import streamlit.components.v1 as components
from theme import (
    COLOR_BG, COLOR_PANEL, COLOR_PANEL_ALT, COLOR_MUTED_GREEN,
    COLOR_LIME, COLOR_SAND, COLOR_OFF_WHITE, COLOR_MUTED_TEXT,
    COLOR_RED, COLOR_BORDER, set_active_section
)


def render_concept_animation_html(active_phase: str = "normal") -> str:
    """Renders a clean, elegant visual network illustration demonstrating the 3 stages."""
    is_normal = (active_phase == "normal")
    is_failure = (active_phase == "failure")
    is_recovery = (active_phase == "recovery")

    # Colors for elements
    relay1_color = COLOR_RED if (is_failure or is_recovery) else COLOR_MUTED_GREEN
    relay1_status = "FAILED" if (is_failure or is_recovery) else "Operational"
    
    link_100_101_stroke = COLOR_RED if (is_failure or is_recovery) else COLOR_LIME
    link_100_101_dash = "4 4" if (is_failure or is_recovery) else "none"

    link_101_103_stroke = COLOR_RED if (is_failure or is_recovery) else COLOR_LIME
    link_101_103_dash = "4 4" if (is_failure or is_recovery) else "none"

    # Bypass link 100 -> 102
    link_bypass1_stroke = COLOR_SAND if is_recovery else "#3B5A4B"
    link_bypass1_dash = "6 3" if is_recovery else "none"
    link_bypass1_width = "3.5" if is_recovery else "1.5"

    # Bypass link 102 -> 103
    link_bypass2_stroke = COLOR_SAND if is_recovery else "#3B5A4B"
    link_bypass2_dash = "6 3" if is_recovery else "none"
    link_bypass2_width = "3.5" if is_recovery else "1.5"

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <style>
        body {{
            margin: 0;
            background: #1E352C;
            color: #F1F0E8;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            overflow: hidden;
            border: 1px solid #3B5A4B;
            border-radius: 10px;
        }}
        svg {{
            width: 100%;
            height: 290px;
        }}
        .node-base {{
            transition: all 0.4s ease;
        }}
        .label {{
            fill: #F1F0E8;
            font-size: 11px;
            font-weight: 700;
            text-anchor: middle;
            dominant-baseline: central;
        }}
        .sublabel {{
            fill: #AAB9AA;
            font-size: 9px;
            font-weight: 600;
            text-anchor: middle;
        }}
        .pulsing-packet {{
            animation: movePacket 2.5s infinite ease-in-out;
        }}
        @keyframes dash {{
            to {{ stroke-dashoffset: -20; }}
        }}
        .animated-link {{
            animation: dash 1s linear infinite;
        }}
    </style>
    </head>
    <body>
    <svg viewBox="0 0 760 290">
        <!-- Background Grid Depth Guides -->
        <line x1="30" y1="50" x2="730" y2="50" stroke="#284438" stroke-dasharray="4 4" stroke-width="1" />
        <line x1="30" y1="145" x2="730" y2="145" stroke="#284438" stroke-dasharray="4 4" stroke-width="1" />
        <line x1="30" y1="240" x2="730" y2="240" stroke="#284438" stroke-dasharray="4 4" stroke-width="1" />

        <text x="35" y="45" fill="#718B68" font-size="9" font-weight="700">SEA SURFACE</text>
        <text x="660" y="235" fill="#718B68" font-size="9" font-weight="700">SEA FLOOR</text>

        <!-- Communication Links -->
        <!-- Bypass Link 100 -> 102 -->
        <line x1="90" y1="220" x2="270" y2="250" stroke="{link_bypass1_stroke}" stroke-width="{link_bypass1_width}" stroke-dasharray="{link_bypass1_dash}" class="{"animated-link" if is_recovery else ""}" />
        <!-- Bypass Link 102 -> 103 -->
        <line x1="270" y1="250" x2="450" y2="150" stroke="{link_bypass2_stroke}" stroke-width="{link_bypass2_width}" stroke-dasharray="{link_bypass2_dash}" class="{"animated-link" if is_recovery else ""}" />

        <!-- Primary Link 100 -> 101 -->
        <line x1="90" y1="220" x2="270" y2="110" stroke="{link_100_101_stroke}" stroke-width="{"3" if is_normal else "2"}" stroke-dasharray="{link_100_101_dash}" />
        <!-- Primary Link 101 -> 103 -->
        <line x1="270" y1="110" x2="450" y2="150" stroke="{link_101_103_stroke}" stroke-width="{"3" if is_normal else "2"}" stroke-dasharray="{link_101_103_dash}" />

        <!-- Fixed Trunk Link 103 -> 104 -->
        <line x1="450" y1="150" x2="590" y2="90" stroke="{"#C5D86D" if not is_failure else "#718B68"}" stroke-width="2.5" />
        <!-- Fixed Trunk Link 104 -> Sink 199 -->
        <line x1="590" y1="90" x2="690" y2="45" stroke="{"#C5D86D" if not is_failure else "#718B68"}" stroke-width="2.8" />

        <!-- Animated Data Packet -->
        {"<circle cx='90' cy='220' r='6' fill='#C5D86D' filter='drop-shadow(0 0 6px #C5D86D)'><animate attributeName='cx' values='90;270;450;590;690' dur='3s' repeatCount='indefinite'/><animate attributeName='cy' values='220;110;150;90;45' dur='3s' repeatCount='indefinite'/></circle>" if is_normal else ""}
        {"<circle cx='270' cy='110' r='14' fill='none' stroke='#D96C63' stroke-width='2'><animate attributeName='r' values='10;28' dur='1.2s' repeatCount='indefinite'/><animate attributeName='opacity' values='1;0' dur='1.2s' repeatCount='indefinite'/></circle>" if is_failure else ""}
        {"<circle cx='90' cy='220' r='6' fill='#E5A875' filter='drop-shadow(0 0 6px #E5A875)'><animate attributeName='cx' values='90;270;450;590;690' dur='3.2s' repeatCount='indefinite'/><animate attributeName='cy' values='220;250;150;90;45' dur='3.2s' repeatCount='indefinite'/></circle>" if is_recovery else ""}

        <!-- Node 100: Source -->
        <circle cx="90" cy="220" r="22" fill="#223B2F" stroke="#C5D86D" stroke-width="3.5" class="node-base" />
        <text x="90" y="220" class="label">100</text>
        <text x="90" y="254" class="sublabel">SOURCE (sends data)</text>

        <!-- Node 101: Primary Relay (Subject to failure) -->
        <circle cx="270" cy="110" r="19" fill="{"#3A1E1C" if (is_failure or is_recovery) else "#1E352C"}" stroke="{relay1_color}" stroke-width="3" class="node-base" />
        <text x="270" y="110" class="label">101</text>
        <text x="270" y="80" class="sublabel" fill="{relay1_color}">SENSOR 101 ({relay1_status})</text>

        <!-- Node 102: Bypass Detour Relay -->
        <circle cx="270" cy="250" r="19" fill="#1E352C" stroke="{"#E5A875" if is_recovery else "#718B68"}" stroke-width="{"3" if is_recovery else "2"}" class="node-base" />
        <text x="270" y="250" class="label">102</text>
        <text x="270" y="278" class="sublabel" fill="{"#E5A875" if is_recovery else "#AAB9AA"}">BACKUP SENSOR 102</text>

        <!-- Node 103: Merger Relay -->
        <circle cx="450" cy="150" r="19" fill="#1E352C" stroke="#718B68" stroke-width="2.5" class="node-base" />
        <text x="450" y="150" class="label">103</text>
        <text x="450" y="178" class="sublabel">SENSOR 103</text>

        <!-- Node 104: Trunk Relay -->
        <circle cx="590" cy="90" r="19" fill="#1E352C" stroke="#718B68" stroke-width="2.5" class="node-base" />
        <text x="590" y="90" class="label">104</text>
        <text x="590" y="118" class="sublabel">SENSOR 104</text>

        <!-- Node 199: Surface Sink -->
        <rect x="670" y="25" width="40" height="38" rx="8" fill="#34281E" stroke="#E5A875" stroke-width="3" class="node-base" />
        <text x="690" y="44" class="label">199</text>
        <text x="690" y="74" class="sublabel" fill="#E5A875">SINK (collects data)</text>
    </svg>
    </body>
    </html>
    """
    return html


def _card(icon: str, title: str, body: str) -> str:
    return f"""
    <div class='moss-card' style='height: 100%;'>
        <div class='moss-card-header'>
            <span class='moss-card-title'>{icon} {title}</span>
        </div>
        <p style='color: {COLOR_OFF_WHITE}; font-size: 0.95rem; line-height: 1.6; margin: 0;'>{body}</p>
    </div>
    """


def _step(title: str, body: str) -> str:
    return (f"<div style='background:{COLOR_PANEL_ALT}; border-radius:8px; padding:12px;'>"
            f"<div style='color:{COLOR_LIME}; font-weight:800; font-size:1.05rem;'>{title}</div>"
            f"<div style='color:{COLOR_OFF_WHITE}; font-size:0.9rem; line-height:1.5;'>{body}</div></div>")


STAGE_TEXT = {
    "normal": (COLOR_LIME, "Everything works",
               "Data travels <b>100 &rarr; 101 &rarr; 103 &rarr; 104 &rarr; sink</b>. "
               "Every sensor that receives a packet sends a short reply back, so the sender knows it arrived. "
               "Good replies make the sender trust that neighbour more."),
    "failure": (COLOR_RED, "A sensor breaks",
                "Sensor <b>101</b> stops working (for example, its battery is empty). "
                "Sensor 100 sends a packet but gets <b>no reply</b>, so it lowers its score for 101. "
                "After two missed replies in a row, 100 decides that 101 is broken."),
    "recovery": (COLOR_SAND, "The network heals itself",
                 "Sensor 100 looks at its other neighbours and picks the best one: <b>102</b>. "
                 "Data now travels <b>100 &rarr; 102 &rarr; 103 &rarr; 104 &rarr; sink</b> and keeps arriving. "
                 "Sensor 100 also <b>remembers</b> that 102 worked well, so next time it can use it from the start."),
}

GLOSSARY = """
| Word | Simple meaning |
|---|---|
| **Node / sensor** | One underwater device that measures and forwards data |
| **Source** | The sensor that creates the data (at the sea floor) |
| **Sink** | The collector at the surface that receives all data |
| **Packet** | One small piece of data sent through the network |
| **Hop** | One step from a sensor to its neighbour |
| **ACK (reply)** | A short "got it" message sent back by the neighbour |
| **Timeout** | Waiting for a reply that never came |
| **Q-value** | A number each sensor keeps for each neighbour: how much it trusts sending through it. Higher = better |
| **Reward** | Points that change the Q-value: plus for a reply or delivery, minus for no reply |
| **Reinforcement learning** | Learning by trying and getting rewards, like learning which road has less traffic |
| **Heuristic rules** | Simple common-sense rules, e.g. "prefer neighbours closer to the surface with more battery" |
| **PDR** | Packet Delivery Ratio: how many sent packets reached the sink (in %) |
| **Training** | Running many simulations so the sensors learn good Q-values |
"""


def render_overview_view():
    """Project overview in plain language."""
    st.markdown(f"""
    <div style='margin-bottom: 1.5rem;'>
        <h1 style='color: {COLOR_OFF_WHITE}; font-size: 2.1rem; font-weight: 800; margin-bottom: 0.3rem;'>
            Self-Healing Underwater Sensor Network
        </h1>
        <p style='color: {COLOR_MUTED_TEXT}; font-size: 1.1rem; line-height: 1.5;'>
            Sensors under the sea pass data to each other until it reaches the surface.
            If one sensor breaks, the network finds a new path by itself &mdash; and learns from it.
        </p>
    </div>
    """, unsafe_allow_html=True)

    # The idea in three cards: setting -> problem -> solution
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(_card(
            "🌊", "1. The setting",
            "Many small sensors sit underwater and measure things like temperature or pressure. "
            "Radio does not work well in water, so they talk using <b>sound</b>. "
            "Each sensor can only reach nearby sensors, so data is passed <b>hop by hop</b> "
            "until it reaches the <b>sink</b> (a collector at the surface)."), unsafe_allow_html=True)
    with c2:
        st.markdown(_card(
            "⚠️", "2. The problem",
            "A sensor in the middle of the path can stop working &mdash; for example its battery runs out. "
            "Then every packet sent to it is <b>lost</b> and the data never reaches the sink. "
            "Nobody can go underwater to fix it, so the network must fix itself."), unsafe_allow_html=True)
    with c3:
        st.markdown(_card(
            "🧠", "3. Our solution",
            "Each sensor checks if its neighbour <b>replies</b> after receiving a packet. "
            "No reply means the neighbour may be broken, so the packet goes through <b>another neighbour</b>. "
            "Using <b>reinforcement learning</b>, every sensor remembers which neighbours worked well, "
            "so next time it picks a good path straight away."), unsafe_allow_html=True)

    # How a sensor decides, in 4 steps
    steps = "".join([
        _step("Step 1 &middot; Look", "List the neighbours that are closer to the surface."),
        _step("Step 2 &middot; Score", "Give each one a score: <b>simple rules</b> (closer to the sink, more battery, good link) "
                                       "+ <b>past experience</b> (its Q-value)."),
        _step("Step 3 &middot; Send", "Send the packet to the neighbour with the best score and wait for a reply."),
        _step("Step 4 &middot; Learn", f"Reply came: that neighbour's score goes <b style='color:{COLOR_LIME};'>up</b>. "
                                       f"No reply: it goes <b style='color:{COLOR_RED};'>down</b>. "
                                       "Two missed replies in a row: treat it as broken."),
    ])
    st.markdown(f"""
    <div class='moss-card' style='margin-top: 1rem;'>
        <div class='moss-card-header'>
            <span class='moss-card-title'>How each sensor decides where to send a packet</span>
        </div>
        <div style='display:grid; grid-template-columns: repeat(4, 1fr); gap: 12px;'>{steps}</div>
    </div>
    """, unsafe_allow_html=True)

    # Story in 3 stages with the picture
    st.markdown(f"""
    <div class='moss-card' style='margin-top: 0.5rem; margin-bottom: 0.6rem;'>
        <div class='moss-card-header'>
            <span class='moss-card-title'>See it happen &mdash; pick a stage</span>
        </div>
        <p style='color: {COLOR_MUTED_TEXT}; font-size: 0.9rem; margin: 0;'>
            A small example: the source at the sea floor sends data to the sink at the surface.
        </p>
    </div>
    """, unsafe_allow_html=True)

    col_sel1, col_sel2 = st.columns([1, 2])
    with col_sel1:
        concept_phase = st.radio(
            "Stage:",
            ["1. Everything works", "2. A sensor breaks", "3. The network heals itself"],
            key="concept_phase_selector"
        )
    phase_key = "normal" if concept_phase.startswith("1") else ("failure" if concept_phase.startswith("2") else "recovery")

    color, title, body = STAGE_TEXT[phase_key]
    with col_sel2:
        st.markdown(f"""
        <div style='background: {COLOR_PANEL_ALT}; border: 1px solid {color}; padding: 12px 16px; border-radius: 8px;'>
            <div style='color: {color}; font-weight: 700; font-size: 1rem; margin-bottom: 4px;'>{title}</div>
            <div style='color: {COLOR_OFF_WHITE}; font-size: 0.92rem; line-height: 1.5;'>{body}</div>
        </div>
        """, unsafe_allow_html=True)

    components.html(render_concept_animation_html(phase_key), height=305)

    with st.expander("📖 Words used in this app (simple meanings)", expanded=False):
        st.markdown(GLOSSARY)

    st.markdown(f"""
    <div class='moss-card' style='margin-top: 1rem;'>
        <div class='moss-card-header'>
            <span class='moss-card-title'>How to use this app</span>
        </div>
        <ol style='color: {COLOR_OFF_WHITE}; font-size: 0.93rem; line-height: 1.8; margin: 0; padding-left: 1.2rem;'>
            <li><b>Build Network</b> &mdash; place sensors and choose which sensor breaks, and when.</li>
            <li><b>Simulation</b> &mdash; run it, watch packets move and each sensor's Q-values change, then compare before vs after.</li>
            <li><b>Training</b> &mdash; run many simulations so the network learns, then compare an untrained vs a trained network.</li>
            <li><b>History</b> &mdash; open any earlier simulation again.</li>
            <li><b>Compare</b> &mdash; run our agent and other methods (DBR, EEDBR, rules only) on the same failure and compare graphs.</li>
        </ol>
    </div>
    """, unsafe_allow_html=True)

    _, c_nav2 = st.columns([3, 1])
    with c_nav2:
        if st.button("Start: Build Network >>", use_container_width=True, key="btn_overview_to_builder"):
            set_active_section("Build Network")
            st.rerun()



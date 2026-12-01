"""
app.py - AquaNet V2: Self-Healing Underwater Wireless Sensor Network Studio
Main Application Entry Point.
Strict Palette: Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
NO BLUE OR CYAN AS DOMINANT COLOR.
"""

import streamlit as st

# Configure page layout and browser title
st.set_page_config(
    page_title="AquaNet Studio | Self-Healing UWSN",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

from theme import (
    get_custom_css,
    COLOR_BG,
    COLOR_PANEL,
    COLOR_LIME,
    COLOR_SAND,
    COLOR_OFF_WHITE,
    COLOR_MUTED_TEXT,
    COLOR_BORDER,
    set_active_section
)
from models.uwsn_graph import get_template_topology
from views.overview import render_overview_view
from views.build_network import render_build_network_view
from views.simulate_simple import render_simulate_view
from views.training import render_training_view
from views.history import render_history_view
from views.compare import render_compare_view
from views.records import render_records_view


import json as _json
import os as _os
from models.uwsn_graph import NetworkGraph as _NetworkGraph
from utils.network_identity import resolve as _resolve_network, demo_network as _demo_network

_LAST_NETWORK_FILE = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "last_network.json")


def _load_last_network():
    """Re-open the network (and its failure settings) the user built last time."""
    try:
        with open(_LAST_NETWORK_FILE, "r", encoding="utf-8") as f:
            return _NetworkGraph.from_dict(_json.load(f))
    except Exception:
        return None


def _save_last_network(graph) -> None:
    try:
        data = graph.to_dict()
        if st.session_state.get("_last_saved_network") != data:
            with open(_LAST_NETWORK_FILE, "w", encoding="utf-8") as f:
                _json.dump(data, f, indent=2)
            st.session_state["_last_saved_network"] = data
    except Exception:
        pass


def main():
    # 1. Inject Deep Forest & Dark Moss Custom Styles
    st.markdown(get_custom_css(), unsafe_allow_html=True)

    # 2. Session State Initialization & Safe Navigation Synchronization
    # Process any pending navigation requested by buttons BEFORE widget instantiation
    if st.session_state.get("pending_nav"):
        target_section = st.session_state.pop("pending_nav")
        st.session_state.active_nav = target_section
        st.session_state.top_nav_radio = target_section

    if "active_nav" not in st.session_state:
        st.session_state.active_nav = "Overview"

    if "top_nav_radio" not in st.session_state:
        st.session_state.top_nav_radio = st.session_state.active_nav

    if "network_graph" not in st.session_state:
        st.session_state.network_graph = _load_last_network() or _demo_network()

    # Which saved network is on the canvas? (+-5 m match -> its trained agent is used; otherwise a new network)
    _g, _info = _resolve_network(_NetworkGraph.from_dict(st.session_state.network_graph.to_dict()))
    if _info.get("renumbered"):
        st.session_state.selected_node_id = None   # sensor numbers changed to the saved ones
    st.session_state.network_graph = _g
    st.session_state.network_identity = _info

    # 3. Top Branding & Navigation Bar
    nav_options = ["Overview", "Build Network", "Simulation", "Training", "Compare", "Records"]  # History: kept in code, added back later
    current_index = nav_options.index(st.session_state.active_nav) if st.session_state.active_nav in nav_options else 0

    col_brand, col_nav = st.columns([1.2, 2.8])

    with col_brand:
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; gap:12px; padding: 6px 0;">
                <div style="background:{COLOR_LIME}; color:{COLOR_BG}; font-weight:900; font-size:1.15rem; padding:4px 10px; border-radius:8px; letter-spacing:0.04em;">
                    AquaNet
                </div>
                <div>
                    <div style="color:{COLOR_OFF_WHITE}; font-weight:700; font-size:1.05rem; letter-spacing:-0.01em;">Self-Healing UWSN Studio</div>
                    <div style="color:{COLOR_MUTED_TEXT}; font-size:0.75rem;">Acoustic Network &bull; Q-Learning + Heuristic Self-Healing</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

    with col_nav:
        def on_nav_change():
            st.session_state.active_nav = st.session_state.top_nav_radio

        selected_nav = st.radio(
            "Navigation Menu",
            nav_options,
            index=current_index,
            horizontal=True,
            label_visibility="collapsed",
            key="top_nav_radio",
            on_change=on_nav_change
        )
        st.session_state.active_nav = selected_nav

    st.markdown(f"<div style='border-bottom: 1px solid {COLOR_BORDER}; margin: 8px 0 20px 0;'></div>", unsafe_allow_html=True)

    # 4. View Routing
    active_section = st.session_state.active_nav

    if active_section == "Overview":
        render_overview_view()
    elif active_section == "Build Network":
        render_build_network_view()
    elif active_section == "Simulation":
        render_simulate_view()
    elif active_section == "Training":
        render_training_view()
    elif active_section == "History":
        render_history_view()
    elif active_section == "Compare":
        render_compare_view()
    elif active_section == "Records":
        render_records_view()
    else:
        render_overview_view()

    if "network_graph" in st.session_state:
        _save_last_network(st.session_state.network_graph)

    # 5. Persistent Global Footer
    st.markdown(
        f"""
        <div style="border-top:1px solid {COLOR_BORDER}; margin-top:3rem; padding-top:1rem; display:flex; justify-content:space-between; align-items:center; color:{COLOR_MUTED_TEXT}; font-size:0.78rem;">
            <div>
                <strong style="color:{COLOR_OFF_WHITE};">AquaNet V2</strong> — Self-Healing Underwater Wireless Sensor Network Platform
            </div>
            <div>
                Powered by <strong>NS-3.41 + Aqua-Sim NG</strong> &bull; Q-Learning RL Engine &bull; Deep Forest Theme
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


if __name__ == "__main__":
    main()

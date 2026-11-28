"""
network_canvas.py - Large Interactive HTML5 / SVG Network Canvas for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks
Strict Theme Requirement: NO BLUE. Deep Forest (#172923), Dark Moss (#284438), Lime (#C5D86D), Warm Sand (#E5A875), Red (#D96C63).
"""

import os
import json
from typing import Dict, Any, Optional
import streamlit.components.v1 as components


_COMPONENT_DIR = os.path.dirname(os.path.abspath(__file__))
_CANVAS_WIDGET_DIR = os.path.join(_COMPONENT_DIR, "canvas_widget")
_CANVAS_INDEX_HTML = os.path.join(_CANVAS_WIDGET_DIR, "index.html")

_canvas_component = components.declare_component(
    "aquanet_network_canvas_v3",
    path=_CANVAS_WIDGET_DIR
)


def render_network_canvas(
    graph_dict: Dict[str, Any],
    selected_node_id: Optional[int] = None,
    canvas_height: int = 580,
    key: str = "aquanet_network_canvas"
) -> Optional[Dict[str, Any]]:
    """
    Renders the bidirectional interactive SVG network canvas component.
    Returns any user canvas mutation event dictionary emitted back to Streamlit.
    """
    return _canvas_component(
        graph_dict=graph_dict,
        selected_node_id=selected_node_id,
        canvas_height=canvas_height,
        key=key,
        default=None
    )


def render_network_canvas_html(
    graph_dict: Dict[str, Any],
    selected_node_id: Optional[int] = None,
    canvas_height: int = 580
) -> str:
    """
    Renders a self-contained, interactive HTML5 / SVG Network Builder canvas string.
    Shares the exact canonical frontend markup/JS from canvas_widget/index.html.
    Supports node dragging, link drawing, node selection, deletion, range rings, and JSON copy.
    """
    with open(_CANVAS_INDEX_HTML, "r", encoding="utf-8") as f:
        html_template = f.read()

    graph_json = json.dumps(graph_dict)
    sel_id = str(selected_node_id) if selected_node_id is not None else "null"

    html_code = (
        html_template
        .replace('height: 580px;', f'height: {int(canvas_height)}px;')
        .replace('let canvasMode = "__CANVAS_MODE__";', 'let canvasMode = "standalone";')
        .replace(
            'let graph = /*__INITIAL_GRAPH_JSON__*/ { name: "Empty Canvas", nodes: [], links: [], failure_config: {} };',
            f'let graph = {graph_json};'
        )
        .replace('let selectedNodeId = /*__SELECTED_NODE_ID__*/ null;', f'let selectedNodeId = {sel_id};')
        .replace('let canvasHeight = /*__CANVAS_HEIGHT__*/ 580;', f'let canvasHeight = {int(canvas_height)};')
    )
    return html_code

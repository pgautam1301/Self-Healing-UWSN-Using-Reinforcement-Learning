import sys
import os
import re

app_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, app_dir)

from models.uwsn_graph import get_template_topology
from components.network_canvas import render_network_canvas_html
from components.sim_player import render_sim_player_html
from theme import get_custom_css

def test_keyboard_interactions():
    print("Testing Keyboard & Interaction System for AquaNet V2...")

    # 1. Test Network Canvas HTML Keyboard Listeners
    g = get_template_topology("6-Node Verified Self-Healing")
    canvas_html = render_network_canvas_html(g.to_dict())

    required_canvas_keys = [
        "Delete", "Backspace", "Escape", 
        "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
        "Tab", "Enter", "activeEl.tagName === \"INPUT\""
    ]
    for key_pattern in required_canvas_keys:
        assert key_pattern in canvas_html, f"Missing '{key_pattern}' in Network Canvas keyboard handler"
    print("  [PASS] Network Canvas keyboard shortcuts (Delete, Backspace, Esc, Arrows, Tab, Enter) verified")

    assert 'tabindex="0"' in canvas_html, "Network canvas container missing tabindex='0' for keyboard focus"
    print("  [PASS] Network Canvas container has tabindex='0' for reliable keyboard focus")

    # 2. Test Simulation Player Keyboard Listeners
    sim_html = render_sim_player_html(g.to_dict(), g.compute_simulation_routing())
    required_sim_keys = [
        "btnPlayPause.click()", "btnRestart.click()", 
        "speedPills[0].click()", "Escape", "activeEl.tagName === \"INPUT\""
    ]
    for key_pattern in required_sim_keys:
        assert key_pattern in sim_html, f"Missing '{key_pattern}' in Simulation Player keyboard handler"
    print("  [PASS] Simulation Player keyboard controls (Space, R, 1-4, Esc) verified")

    assert 'tabindex="0"' in sim_html, "Simulation player container missing tabindex='0' for keyboard focus"
    print("  [PASS] Simulation Player container has tabindex='0' for reliable keyboard focus")

    # 3. Test Theme CSS Focus & Caret Rules
    css = get_custom_css()
    assert "caret-color" in css, "Missing caret-color in theme CSS"
    assert ":focus-within" in css, "Missing :focus-within in theme CSS"
    assert ":focus-visible" in css, "Missing :focus-visible in theme CSS"
    print("  [PASS] Theme CSS focus indicators, caret-color, and visible focus rings verified")

    # 4. Test Forms & Enter Key in build_network.py
    with open(os.path.join(app_dir, "views", "build_network.py"), "r", encoding="utf-8") as f:
        bn_code = f.read()
    
    assert "st.form(key=f\"node_editor_form_" in bn_code, "Node editor not wrapped in st.form"
    assert "st.form_submit_button(\"Apply Node Changes (Enter" in bn_code, "Node editor missing Enter submit button"
    assert "st.form(key=f\"form_edit_link_" in bn_code, "Link editor not wrapped in st.form"
    assert "key=f\"name_input_" in bn_code, "Node name input missing unique key"
    print("  [PASS] Build Network forms with Enter-key submission and unique widget keys verified")

    print("\nALL KEYBOARD & INTERACTION VERIFICATION CHECKS PASSED!")

if __name__ == "__main__":
    test_keyboard_interactions()

import sys
import os
import re

app_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, app_dir)

from models.uwsn_graph import get_template_topology, NetworkGraph, Node, Link
from components.network_canvas import render_network_canvas_html
from components.sim_player import render_sim_player_html
from utils.benchmark_loader import load_p10_demonstration_runs, load_p6_benchmark_summary, load_p5_seed_results
from theme import set_active_section

def test_full_system_audit():
    print("=================================================================")
    print("AQUANET SYSTEM AUDIT & INTERACTION CONTROL VERIFICATION")
    print("=================================================================")

    # -----------------------------------------------------------------
    # 1. AUDIT INTERNAL LABELS (Section A)
    # -----------------------------------------------------------------
    print("\n[TEST 1] Auditing User-Facing Code for Internal Development Labels...")
    forbidden_pattern = re.compile(r'\b(p10\.[0-9]+|p6\.[0-9]+|p5\.[0-9]+|p4 fault|milestone\s*p)\b', re.IGNORECASE)
    
    view_files = ["tested_results.py", "simulation.py", "overview.py", "build_network.py", "app.py"]
    violations = []
    for vf in view_files:
        path = os.path.join(app_dir, "views" if vf != "app.py" else "", vf)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            for l_idx, line in enumerate(f, 1):
                # Ignore raw file paths and comments
                if line.strip().startswith("#") or "results_p" in line or "os.path" in line:
                    continue
                match = forbidden_pattern.search(line)
                if match:
                    violations.append(f"{vf}:{l_idx} -> Found '{match.group(0)}' in line: {line.strip()[:80]}")

    if violations:
        print("  [FAIL] Internal development labels detected:")
        for v in violations:
            print("    ", v)
        assert False, "Internal labels must be removed from user-facing views"
    else:
        print("  [PASS] Zero internal development labels found in user-facing views.")

    # -----------------------------------------------------------------
    # 2. AUDIT LAUNCH SIMULATION VALIDATION & WORKFLOW (Section B)
    # -----------------------------------------------------------------
    print("\n[TEST 2] Testing Launch Simulation Logic & Validation Guards...")
    # Case A: Valid 6-Node Graph
    g_valid = get_template_topology("6-Node Verified Self-Healing")
    is_valid, issues = g_valid.validate_topology()
    assert is_valid is True, "Valid graph failed validation"
    assert len(issues) == 0, f"Unexpected issues on valid graph: {issues}"
    print("  [PASS] Valid topology correctly validated (Source -> Sink connected).")

    # Case B: Invalid Graph (Missing Sink)
    g_invalid = NetworkGraph(name="Invalid Topology")
    g_invalid.add_node(Node(1, role="source", x=100, y=100, depth=90))
    g_invalid.add_node(Node(2, role="sensor", x=200, y=200, depth=50))
    is_valid_inv, issues_inv = g_invalid.validate_topology()
    assert is_valid_inv is False, "Invalid graph falsely passed validation"
    assert any("Missing Sink" in iss for iss in issues_inv), "Failed to detect missing sink"
    print(f"  [PASS] Invalid topology correctly blocked with helpful messages: {issues_inv}")

    # Case C: Disconnected Graph
    g_disconnected = NetworkGraph(name="Disconnected Topology")
    g_disconnected.add_node(Node(1, role="source", x=100, y=100, depth=90))
    g_disconnected.add_node(Node(2, role="sink", x=900, y=100, depth=5))
    g_disconnected.links.clear()
    is_valid_disc, issues_disc = g_disconnected.validate_topology()
    assert is_valid_disc is False, "Disconnected graph falsely passed validation"
    assert any("No communication path exists" in iss for iss in issues_disc), "Failed to detect missing path"
    print(f"  [PASS] Disconnected graph correctly blocked: {issues_disc}")

    # Case D: Auto-play Flag & Player Activation
    routing = g_valid.compute_simulation_routing()
    sim_html_auto = render_sim_player_html(g_valid.to_dict(), routing, auto_play=True)
    assert "play();" in sim_html_auto, "Auto-play trigger missing from simulation player HTML"
    assert "btnPlayPause" in sim_html_auto, "Play/Pause button missing"
    assert "btnRestart" in sim_html_auto, "Restart button missing"
    print("  [PASS] Simulation Player auto-start and playback controls verified.")

    # -----------------------------------------------------------------
    # 3. AUDIT VIEW BENCHMARK RESULTS (Section C)
    # -----------------------------------------------------------------
    print("\n[TEST 3] Testing View Benchmark Results & Data Ingestion...")
    demo_runs = load_p10_demonstration_runs()
    assert len(demo_runs) > 0, "No demonstration runs loaded"
    assert "metrics" in demo_runs[0], "Missing metrics in demonstration run"
    assert "config" in demo_runs[0], "Missing config in demonstration run"
    print(f"  [PASS] Successfully loaded {len(demo_runs)} verified demonstration runs with metrics & configs.")

    multi_proto = load_p6_benchmark_summary()
    assert "dataframe" in multi_proto, "Missing benchmark dataframe"
    df = multi_proto["dataframe"]
    assert len(df) == 5, f"Expected 5 protocols, found {len(df)}"
    assert "Fault-Aware RL (Our Protocol)" in df["Protocol"].values, "Protocols misnamed"
    print(f"  [PASS] Multi-protocol benchmark loaded with {len(df)} protocols.")

    # -----------------------------------------------------------------
    # 4. AUDIT CANVAS INTERACTIVE BUTTONS & SHORTCUTS (Section D)
    # -----------------------------------------------------------------
    print("\n[TEST 4] Testing Network Canvas Interactive Elements...")
    canvas_html = render_network_canvas_html(g_valid.to_dict())
    required_buttons = [
        "btnAddSensor", "btnAddSource", "btnAddSink",
        "btnConnect", "btnRange", "btnDelete", "btnReset", "btnCopyJson"
    ]
    for btn in required_buttons:
        assert f'id="{btn}"' in canvas_html, f"Missing canvas button: {btn}"
        assert f'document.getElementById("{btn}").addEventListener' in canvas_html or f'{btn}.addEventListener' in canvas_html, f"Missing event listener for {btn}"
    print(f"  [PASS] All {len(required_buttons)} Canvas buttons present with active event listeners.")

    print("\n=================================================================")
    print("ALL AQUANET SYSTEM AUDIT CHECKS PASSED SUCCESSFULLY!")
    print("=================================================================")

if __name__ == "__main__":
    test_full_system_audit()

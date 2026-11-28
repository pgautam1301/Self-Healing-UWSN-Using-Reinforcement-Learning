import sys
import os

app_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, app_dir)

from models.uwsn_graph import get_template_topology, NetworkGraph, Node
from components.network_canvas import render_network_canvas_html
from components.sim_player import render_sim_player_html
from utils.benchmark_loader import load_p10_demonstration_runs, load_p6_benchmark_summary, load_p5_seed_results

def test_aquanet_v2():
    print("Testing AquaNet V2 Core Engines...")
    
    # 1. Topology & Routing
    g = get_template_topology("6-Node Verified Self-Healing")
    assert len(g.nodes) == 6, f"Expected 6 nodes, got {len(g.nodes)}"
    assert len(g.links) == 6, f"Expected 6 links, got {len(g.links)}"
    
    r_info = g.compute_simulation_routing()
    p_path = r_info["primary_path"]
    assert p_path == [100, 101, 103, 104, 199], f"Unexpected path: {p_path}"
    print(f"  [PASS] Primary path verified: {p_path}")

    # 2. Failure & Detour Routing
    g.failure_config.failed_nodes = [101]
    r_info_f = g.compute_simulation_routing()
    rec_path = r_info_f["recovery_path"]
    assert rec_path == [100, 102, 103, 104, 199], f"Unexpected recovery path: {rec_path}"
    assert r_info_f["has_recovery"] is True, "Recovery flag not set"
    print(f"  [PASS] Self-healing bypass verified: {rec_path}")

    # 3. Canvas Generation
    canvas_html = render_network_canvas_html(g.to_dict())
    assert "#172923" in canvas_html, "Missing Deep Forest background"
    assert "#C5D86D" in canvas_html, "Missing Lime accent color"
    assert "<svg" in canvas_html, "Missing SVG canvas element"
    print("  [PASS] Interactive Network Canvas HTML generated successfully")

    # 4. Simulation Player Generation
    sim_html = render_sim_player_html(g.to_dict(), r_info_f, auto_play=True)
    assert "#172923" in sim_html, "Missing Deep Forest background"
    assert "btnPlayPause" in sim_html, "Missing player controls"
    assert "<svg" in sim_html, "Missing SVG simulation viewport"
    assert "play();" in sim_html, "Missing auto-play trigger"
    print("  [PASS] Simulation Player HTML and auto-play generated successfully")

    # 5. Benchmark Data Ingestion
    demo_runs = load_p10_demonstration_runs()
    print(f"  [PASS] Loaded {len(demo_runs)} verified live demonstration runs")
    
    bench = load_p6_benchmark_summary()
    assert len(bench["dataframe"]) == 5, "Expected 5 protocols in benchmark"
    print(f"  [PASS] Loaded multi-protocol benchmark across {len(bench['dataframe'])} protocols")

    print("\nALL AQUANET CORE ENGINE TESTS PASSED!")

if __name__ == "__main__":
    test_aquanet_v2()

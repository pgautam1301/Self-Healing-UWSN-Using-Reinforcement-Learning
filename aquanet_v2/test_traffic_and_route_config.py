"""
test_traffic_and_route_config.py - Comprehensive Test Suite for Step 8.2.1:
Packet Count & Initial Route Configuration + Real NS-3 End-to-End Verification.
"""

import os
import sys
import json
import tempfile
import shutil
import unittest

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

from models.uwsn_graph import NetworkGraph, Node, Link, get_template_topology
from utils.ns3_topology_export import (
    validate_graph_for_ns3,
    export_graph_to_ns3_dict,
    export_graph_to_ns3_json,
    validate_ns3_topology_json_file
)
from utils.ns3_runner import (
    validate_runner_config,
    build_ns3_cli_command,
    compute_sufficient_sim_duration,
    run_ns3_simulation,
    MIN_PACKET_COUNT,
    MAX_PACKET_COUNT,
    SUPPORTED_PACKET_INTERVALS
)
from utils.ns3_results_parser import (
    NS3LogParser,
    extract_observed_routes,
    parse_and_save_run_artifacts,
    reconstruct_q_table_from_updates
)
from components.sim_player import render_sim_player_html


class TestTrafficAndRouteConfig(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_step821_")
        self.graph = get_template_topology("6-Node Verified Self-Healing")

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # 1. Packet count configuration
    def test_01_packet_count_validation(self):
        ok, issues = validate_runner_config({"packet_count": 100, "packet_interval": 1.0, "sim_duration": 120.0})
        self.assertTrue(ok, issues)
        ok_min, _ = validate_runner_config({"packet_count": MIN_PACKET_COUNT, "packet_interval": 1.0})
        self.assertTrue(ok_min)
        ok_max, _ = validate_runner_config({"packet_count": MAX_PACKET_COUNT, "packet_interval": 1.0})
        self.assertTrue(ok_max)

        bad_low, issues_low = validate_runner_config({"packet_count": 5})
        self.assertFalse(bad_low)
        self.assertTrue(any("Packet count" in i for i in issues_low))

        bad_high, issues_high = validate_runner_config({"packet_count": 1500})
        self.assertFalse(bad_high)
        self.assertTrue(any("Packet count" in i for i in issues_high))

    # 2. Packet interval configuration
    def test_02_packet_interval_validation(self):
        for iv in SUPPORTED_PACKET_INTERVALS:
            ok, issues = validate_runner_config({"packet_count": 20, "packet_interval": iv})
            self.assertTrue(ok, f"Failed for interval {iv}: {issues}")

        bad, issues = validate_runner_config({"packet_interval": 3.5})
        self.assertFalse(bad)
        self.assertTrue(any("Packet interval" in i for i in issues))

    # 3. Dynamic source-node selection
    def test_03_dynamic_source_selection(self):
        sources = self.graph.get_valid_source_nodes()
        self.assertEqual([n.id for n in sources], [100])

        # Add a second valid source node dynamically and verify active_source_id export
        alt_src = Node(109, name="Alt Source", role="source", x=95.0, y=450.0, depth=90.0, tx_range=260.0)
        self.graph.add_node(alt_src)
        self.graph.add_link(109, 102)
        all_valid = self.graph.get_valid_source_nodes()
        self.assertEqual([n.id for n in all_valid], [100, 109])

        # Validate & export selecting 109 as active source
        ok, errs, _ = validate_graph_for_ns3(self.graph, active_source_id=109)
        self.assertTrue(ok, errs)
        ok_dict, _, d, _ = export_graph_to_ns3_dict(self.graph, active_source_id=109)
        self.assertTrue(ok_dict)
        self.assertEqual(d["source_id"], 109)
        self.assertEqual(d["nodes"][0]["id"], 109)
        # Node 100 should be demoted to relay in this exported run
        n100_entry = [n for n in d["nodes"] if n["id"] == 100][0]
        self.assertEqual(n100_entry["role"], "relay")
        self.assertFalse(n100_entry["is_source"])

    # 4. Manual route selection
    def test_04_manual_route_discovery_and_selection(self):
        paths = self.graph.find_all_simple_paths(100, 199)
        self.assertGreaterEqual(len(paths), 2)
        self.assertIn([100, 101, 103, 104, 199], paths)
        self.assertIn([100, 102, 103, 104, 199], paths)

        ok, errs, warns = self.graph.validate_manual_route([100, 102, 103, 104, 199], source_id=100, sink_id=199)
        self.assertTrue(ok, errs)
        self.assertEqual(len(errs), 0)

    # 5. Automatic route selection
    def test_05_automatic_route_mode(self):
        ok, issues = validate_runner_config({"initial_route_mode": "auto", "packet_count": 50, "packet_interval": 1.0})
        self.assertTrue(ok, issues)

    # 6. Invalid route rejection
    def test_06_invalid_route_rejection(self):
        # Non-existent node
        ok1, errs1, _ = self.graph.validate_manual_route([100, 999, 199], source_id=100, sink_id=199)
        self.assertFalse(ok1)
        self.assertTrue(any("does not exist" in e for e in errs1))

        # Wrong source / sink endpoints
        ok2, errs2, _ = self.graph.validate_manual_route([101, 103, 104], source_id=100, sink_id=199)
        self.assertFalse(ok2)
        self.assertTrue(any("Source Node 100" in e for e in errs2))
        self.assertTrue(any("Sink Node 199" in e for e in errs2))

        # Runner config rejects manual mode without path
        ok_cfg, cfg_issues = validate_runner_config({"initial_route_mode": "manual", "requested_initial_route": []})
        self.assertFalse(ok_cfg)
        self.assertTrue(any("Manual initial route" in i for i in cfg_issues))

    # 7. Disconnected route rejection
    def test_07_disconnected_route_rejection(self):
        # 100 -> 104 has no direct link
        ok, errs, _ = self.graph.validate_manual_route([100, 104, 199], source_id=100, sink_id=199)
        self.assertFalse(ok)
        self.assertTrue(any("No link exists" in e for e in errs))

        # Disabled link rejected
        self.graph.links["100-101"].status = "Disabled"
        ok_dis, errs_dis, _ = self.graph.validate_manual_route([100, 101, 103, 104, 199], source_id=100, sink_id=199)
        self.assertFalse(ok_dis)
        self.assertTrue(any("Disabled" in e for e in errs_dis))

    # 8. Repeated node rejection (loops)
    def test_08_repeated_node_loop_rejection(self):
        ok, errs, _ = self.graph.validate_manual_route([100, 101, 103, 101, 103, 104, 199], source_id=100, sink_id=199)
        self.assertFalse(ok)
        self.assertTrue(any("Loop detected" in e for e in errs))

    # 9. New sensor inclusion in route choices
    def test_09_new_sensor_included_in_routes(self):
        new_relay = Node(205, name="New Relay 205", role="sensor", x=440.0, y=240.0, depth=40.0, tx_range=260.0)
        self.graph.add_node(new_relay)
        self.graph.add_link(101, 205)
        self.graph.add_link(205, 104)

        paths = self.graph.find_all_simple_paths(100, 199)
        self.assertIn([100, 101, 205, 104, 199], paths)
        ok, errs, _ = self.graph.validate_manual_route([100, 101, 205, 104, 199], source_id=100, sink_id=199)
        self.assertTrue(ok, errs)

    # 10. Packet count & interval reaching NS-3 CLI command correctly
    def test_10_packet_count_and_interval_in_cli(self):
        cfg = {
            "sim_duration": 30.0,
            "seed": 10,
            "packet_count": 100,
            "packet_interval": 1.0,
            "traffic_load": "normal"
        }
        cmd = build_ns3_cli_command(cfg, "/mnt/c/topo.json")
        self.assertIn("--packetCount=100", cmd)
        self.assertIn("--packetInterval=1.0", cmd)
        # Duration must be auto-extended beyond 3.0 + 100*1.0 + 15.0 = 118.0s
        self.assertIn("--simStop=118.0", cmd)
        self.assertEqual(compute_sufficient_sim_duration(100, 1.0, 30.0), 118.0)

    # 11 & 12. Log parsing packet count + requested vs actual observed route distinction
    def test_11_12_parser_packet_count_and_route_distinction(self):
        synthetic_log = "\n".join([
            "[SIM-MODE] Scenario=custom ContinuousLearning=TRUE RLWeight=0.08 StateModel=16-STATE Traffic=normal PacketCount=20 PacketInterval=1 SimStop=40 Run=10",
            "[SOURCE-TX] PacketUID=10 Size=154 Time=4s",
            "[RL-CANDIDATE-SELECT] Time=4.01 Node=100 Packet=10 Mode=NORMAL CandidatesEvaluated=2 Selected=101 RLWeight=0.08 SelectedRLScore=0.81 ClosestToSink=101 ClosestDist=350 ClosestRLScore=0.81",
            "[RL-CANDIDATE-SELECT] Time=4.30 Node=101 Packet=10 Mode=NORMAL CandidatesEvaluated=1 Selected=103 RLWeight=0.08 SelectedRLScore=0.85 ClosestToSink=103 ClosestDist=210 ClosestRLScore=0.85",
            "[SINK-RX] PacketUID=10 Bytes=154 Time=4.90s",
            "*** [FAULT-INJECT] Time=12s Failing NodeAddr=101 ***",
            "[SOURCE-TX] PacketUID=20 Size=154 Time=13s",
            "[SELF-HEAL-REROUTE] Time=15.51 Node=100 Packet=20 FailedNeighbor=101 EvaluatedRemaining=1 NewNextHop=102 AltRLScore=0.77",
            "[RL-CANDIDATE-SELECT] Time=15.80 Node=102 Packet=20 Mode=RECOVERY CandidatesEvaluated=1 Selected=103 RLWeight=0.08 SelectedRLScore=0.83 ClosestToSink=103 ClosestDist=210 ClosestRLScore=0.83",
            "[SINK-RX] PacketUID=20 Bytes=154 Time=16.40s",
            "[Q-TABLE-UPDATE] Time=16.5 Node=100 State=1 Action=0 Reward=7.5 NextState=1 OldQ=0.0 NewQ=0.75 DeltaQ=0.75 CumReward=7.5 TotalUpdates=1",
            "[VERIFY-SUMMARY] Scenario=custom SelfHealing=ON SourceTX=20 SinkRX=18 PreFailRX=8 PostFail1RX=10 PostFail2RX=0"
        ])
        parser = NS3LogParser()
        parsed = parser.parse(synthetic_log)
        self.assertEqual(parsed["run_info"]["packet_count_requested"], 20)
        self.assertEqual(parsed["run_info"]["packet_interval_s"], 1.0)
        self.assertEqual(parsed["metrics"]["source_tx"]["value"], 20)
        self.assertEqual(parsed["metrics"]["sink_rx"]["value"], 18)

        obs = parsed["observed_routes"]
        self.assertEqual(obs["initial_observed_route"], [100, 101, 103])
        self.assertEqual(obs["alternate_observed_route"], [100, 102, 103])
        self.assertEqual(len(obs["reroute_decisions"]), 1)
        self.assertEqual(obs["reroute_decisions"][0]["failed_neighbor"], 101)
        self.assertEqual(obs["reroute_decisions"][0]["new_next_hop"], 102)

    # 13, 14, 15. End-to-End Real NS-3 Simulation with Node Failure, Playback, Q-Table, & Part E Artifacts
    def test_13_14_15_real_ns3_end_to_end_self_healing_and_artifacts(self):
        self.graph.failure_config.failed_nodes = [101]
        self.graph.failure_config.failure_time = 10.0

        cfg = {
            "sim_duration": 40.0,
            "seed": 10,
            "traffic_load": "normal",
            "packet_count": 20,
            "packet_interval": 1.0,
            "source_node_id": 100,
            "sink_node_id": 199,
            "initial_route_mode": "manual",
            "requested_initial_route": [100, 102, 103, 104, 199],
            "self_healing": True,
            "continuous_learning": True,
            "rl_weight": 0.08,
            "use_16_states": True
        }

        res = run_ns3_simulation(
            topology=self.graph,
            config=cfg,
            run_label="test_821_real",
            output_base_dir=self.temp_dir
        )
        self.assertTrue(res["success"], res.get("message"))
        out_dir = res["output_dir"]

        ok_parse, parse_msg, parsed = parse_and_save_run_artifacts(out_dir)
        self.assertTrue(ok_parse, parse_msg)

        # Verify exact requested packet count generated
        self.assertEqual(parsed["metrics"]["source_tx"]["value"], 20)
        self.assertGreater(parsed["metrics"]["sink_rx"]["value"], 0)

        # Verify actual observed routes reflect NS-3 VBF behavior + recovery detour
        obs = parsed["observed_routes"]
        self.assertTrue(len(obs["initial_observed_route"]) >= 2)
        self.assertGreater(parsed["metrics"]["route_changes"]["value"], 0)
        self.assertTrue(len(obs["alternate_observed_route"]) >= 2)

        # Verify Part E persisted metadata in parsed_metrics.json & run_config.json
        with open(os.path.join(out_dir, "parsed_metrics.json"), "r", encoding="utf-8") as f:
            pm = json.load(f)
        self.assertEqual(pm["requested_packet_count"], 20)
        self.assertEqual(pm["actual_packet_count_generated"], 20)
        self.assertEqual(pm["packet_interval_s"], 1.0)
        self.assertEqual(pm["source_node_id"], 100)
        self.assertEqual(pm["sink_node_id"], 199)
        self.assertEqual(pm["initial_route_mode"], "manual")
        self.assertEqual(pm["requested_manual_route"], [100, 102, 103, 104, 199])
        self.assertIn("actual_observed_routes", pm)
        self.assertIn("failure_conditions", pm)
        self.assertEqual(pm["rl_learning_mode"], "Continuous Online Learning")
        self.assertIn("final_q_table", pm)

        # Verify live Q-table compatibility
        q_updates = parsed.get("q_updates", [])
        self.assertGreater(len(q_updates), 0)
        q_mat = reconstruct_q_table_from_updates(q_updates, node_id=101)
        self.assertEqual(len(q_mat), 16)

        # Verify sim_player compatibility
        html = render_sim_player_html(
            self.graph.to_dict(),
            self.graph.compute_simulation_routing(),
            events=parsed["events"],
            sim_duration=cfg["sim_duration"]
        )
        self.assertIn("simSvg", html)
        self.assertIn("FAULT_INJECT", html)

    # 16. Legacy NS-3 runner backward compatibility
    def test_16_runner_backward_compatibility(self):
        legacy_cfg = {
            "sim_duration": 60.0,
            "seed": 10,
            "rl_weight": 0.08,
            "traffic_load": "normal",
            "use_16_states": True,
            "continuous_learning": True,
            "self_healing": True
        }
        cmd = build_ns3_cli_command(legacy_cfg, "/mnt/c/topo.json")
        self.assertFalse(any(arg.startswith("--packetCount=") for arg in cmd))
        self.assertFalse(any(arg.startswith("--packetInterval=") for arg in cmd))

    # 17. Topology exporter compatibility
    def test_17_topology_exporter_compatibility(self):
        out_json = os.path.join(self.temp_dir, "compat_topo.json")
        ok, msg, abs_p, _ = export_graph_to_ns3_json(self.graph, out_json)
        self.assertTrue(ok, msg)
        val_ok, val_msg, _ = validate_ns3_topology_json_file(abs_p)
        self.assertTrue(val_ok, val_msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)

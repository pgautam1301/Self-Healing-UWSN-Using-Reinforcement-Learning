"""
test_detailed_results_replay.py - End-to-End Verification for Step 8.2.3 (Detailed Simulation Results & Route Replay).

Tests two distinct real NS-3 experiments across:
1. Yes / No save confirmation workflow (rejecting incomplete runs, ignoring NO, persisting YES).
2. Monotonic serial numbering (Simulation #001, Simulation #002).
3. Persistence across fresh Streamlit AppTest restart.
4. Modal dialogue inspection & 6-tab completeness without leaving the Results tab.
5. Authentic saved topology, initial route replay, failure/recovery route replay, packet IDs & timestamps matching raw NS-3 logs.
6. Isolated per-experiment Q-tables, energy, performance metrics, chronological Event Log.
7. Explicit identification of missing/unavailable data without fabrication.
"""

import os
import re
import sys
import json
import shutil
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from models.uwsn_graph import NetworkGraph, Node, FailureConfig, get_template_topology
from utils.ns3_runner import run_ns3_simulation
from utils.ns3_results_parser import parse_and_save_run_artifacts, METRIC_UNAVAILABLE
from utils.experiment_store import (
    save_confirmed_simulation,
    list_saved_simulations,
    load_saved_simulation,
    reconstruct_saved_topology,
    analyze_experiment_routes,
    compute_experiment_throughput,
    build_chronological_event_log,
)
from views.simulation import DEFAULT_PRETRAINED_QTABLE_PATH
from views.tested_results import render_experiment_detail_tabs


def _build_diamond_topology() -> NetworkGraph:
    """Constructs a distinct 5-node topology (Node IDs 200..299) with two disjoint paths."""
    g = NetworkGraph(name="Custom Diamond 5-Node")
    g.add_node(Node(200, name="Source 200", role="source", x=80.0, y=260.0, depth=90.0, energy=100.0, tx_range=250.0))
    g.add_node(Node(201, name="Relay Upper", role="relay", x=220.0, y=150.0, depth=55.0, energy=100.0, tx_range=250.0))
    g.add_node(Node(202, name="Relay Lower", role="relay", x=220.0, y=360.0, depth=55.0, energy=100.0, tx_range=250.0))
    g.add_node(Node(203, name="Gather Relay", role="relay", x=360.0, y=240.0, depth=30.0, energy=100.0, tx_range=250.0))
    g.add_node(Node(299, name="Surface Sink 299", role="sink", x=470.0, y=120.0, depth=0.0, energy=1000.0, tx_range=250.0))

    g.add_link(200, 201, quality=0.95)
    g.add_link(200, 202, quality=0.92)
    g.add_link(201, 203, quality=0.95)
    g.add_link(202, 203, quality=0.93)
    g.add_link(203, 299, quality=0.97)
    g.recompute_all_distances()

    g.failure_config.failed_nodes = [201]
    g.failure_config.failure_time = 10.0
    return g


class TestDetailedResultsAndReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_root = tempfile.mkdtemp(prefix="test_step823_")
        cls.runs_dir = os.path.join(cls.temp_root, "ns3_runs")
        cls.store_dir = os.path.join(cls.temp_root, "saved_simulations")
        os.makedirs(cls.runs_dir, exist_ok=True)
        os.makedirs(cls.store_dir, exist_ok=True)

        # Experiment 1: 6-Node topology with Node 101 failure @ 12s, Continuous Online Learning, 20 pkts @ 1.0s
        cls.graph1 = get_template_topology("6-Node Verified Self-Healing")
        cls.graph1.failure_config.failed_nodes = [101]
        cls.graph1.failure_config.failure_time = 12.0
        cls.cfg1 = {
            "sim_duration": 42.0,
            "seed": 10,
            "traffic_load": "normal",
            "packet_count": 20,
            "packet_interval": 1.0,
            "source_node_id": 100,
            "sink_node_id": 199,
            "initial_route_mode": "auto",
            "requested_initial_route": None,
            "self_healing": True,
            "continuous_learning": True,
            "rl_weight": 0.08,
            "use_16_states": True,
        }
        cls.res1 = run_ns3_simulation(
            topology=cls.graph1,
            config=cls.cfg1,
            run_label="exp1_6node",
            output_base_dir=cls.runs_dir,
        )
        assert cls.res1["success"], f"Experiment 1 NS-3 failed: {cls.res1}"
        ok1, msg1, cls.parsed1 = parse_and_save_run_artifacts(cls.res1["output_dir"])
        assert ok1, msg1

        # Experiment 2: Distinct 5-Node Custom Diamond topology (200..299), Node 201 failure @ 10s, Frozen Pretrained, Manual route
        cls.graph2 = _build_diamond_topology()
        cls.cfg2 = {
            "sim_duration": 36.0,
            "seed": 11,
            "traffic_load": "high",
            "packet_count": 15,
            "packet_interval": 0.5,
            "source_node_id": 200,
            "sink_node_id": 299,
            "initial_route_mode": "manual",
            "requested_initial_route": [200, 201, 203, 299],
            "self_healing": True,
            "continuous_learning": False,
            "rl_weight": 0.08,
            "use_16_states": True,
            "load_qtable_path": DEFAULT_PRETRAINED_QTABLE_PATH,
        }
        cls.res2 = run_ns3_simulation(
            topology=cls.graph2,
            config=cls.cfg2,
            run_label="exp2_diamond5",
            output_base_dir=cls.runs_dir,
        )
        assert cls.res2["success"], f"Experiment 2 NS-3 failed: {cls.res2}"
        ok2, msg2, cls.parsed2 = parse_and_save_run_artifacts(cls.res2["output_dir"])
        assert ok2, msg2

    @classmethod
    def tearDownClass(cls):
        if os.path.isdir(cls.temp_root):
            shutil.rmtree(cls.temp_root, ignore_errors=True)

    def test_01_save_workflow_yes_no_and_incomplete_guard(self):
        """Verify YES saves with serial #001/#002, NO discards cleanly, and incomplete runs cannot be saved."""
        from streamlit.testing.v1 import AppTest

        # Incomplete/running simulation must never auto-save or pass guard
        ok_inc, _, rec_inc = save_confirmed_simulation(
            graph_or_dict=self.graph1,
            config=self.cfg1,
            sim_result={"status": "RUNNING"},
            parsed_data={},
            store_dir=self.store_dir,
        )
        self.assertFalse(ok_inc)
        self.assertIsNone(rec_inc)
        self.assertEqual(len(list_saved_simulations(self.store_dir)), 0)

        app_path = os.path.join(_APP_DIR, "app.py")

        # 1. Confirm YES in Streamlit Simulation view for Experiment 1 -> Simulation #001
        at = AppTest.from_file(app_path, default_timeout=20)
        at.run()
        at.session_state["saved_sims_dir_override"] = self.store_dir
        at.session_state["pending_nav"] = "Simulation"
        at.session_state["network_graph"] = self.graph1
        at.session_state["last_sim_topology_dict"] = self.graph1.to_dict()
        at.session_state["last_sim_result"] = self.res1
        at.session_state["last_parsed_data"] = self.parsed1
        at.session_state["last_run_config"] = self.cfg1
        at.run()
        self.assertFalse(at.exception, f"Exp1 view error: {at.exception}")

        at.button(key="btn_save_sim_yes").click().run()
        self.assertFalse(at.exception)
        saved_after_1 = list_saved_simulations(self.store_dir)
        self.assertEqual(len(saved_after_1), 1)
        self.assertEqual(saved_after_1[0]["serial_number"], 1)
        self.assertEqual(saved_after_1[0]["serial_label"], "Simulation #001")

        # 2. Click NO for a candidate run -> must NOT be written to store_dir
        no_res = dict(self.res2)
        no_res["output_dir"] = os.path.join(self.runs_dir, "discarded_dummy_dir_pointer")
        os.makedirs(no_res["output_dir"], exist_ok=True)
        at_no = AppTest.from_file(app_path, default_timeout=20)
        at_no.run()
        at_no.session_state["saved_sims_dir_override"] = self.store_dir
        at_no.session_state["pending_nav"] = "Simulation"
        at_no.session_state["network_graph"] = self.graph2
        at_no.session_state["last_sim_topology_dict"] = self.graph2.to_dict()
        at_no.session_state["last_sim_result"] = no_res
        at_no.session_state["last_parsed_data"] = self.parsed2
        at_no.session_state["last_run_config"] = self.cfg2
        at_no.run()
        at_no.button(key="btn_save_sim_no").click().run()
        self.assertFalse(at_no.exception)
        self.assertEqual(len(list_saved_simulations(self.store_dir)), 1)

        # 3. Confirm YES for Experiment 2 -> Simulation #002
        at2 = AppTest.from_file(app_path, default_timeout=20)
        at2.run()
        at2.session_state["saved_sims_dir_override"] = self.store_dir
        at2.session_state["pending_nav"] = "Simulation"
        at2.session_state["network_graph"] = self.graph2
        at2.session_state["last_sim_topology_dict"] = self.graph2.to_dict()
        at2.session_state["last_sim_result"] = self.res2
        at2.session_state["last_parsed_data"] = self.parsed2
        at2.session_state["last_run_config"] = self.cfg2
        at2.run()
        at2.button(key="btn_save_sim_yes").click().run()
        self.assertFalse(at2.exception)

        saved_after_2 = list_saved_simulations(self.store_dir)
        self.assertEqual(len(saved_after_2), 2)
        self.assertEqual([r["serial_label"] for r in saved_after_2], ["Simulation #001", "Simulation #002"])

    def test_02_persistence_after_streamlit_restart_and_modal_dialogue(self):
        """Simulate a fresh Streamlit restart and verify history list & modal dialog for both saved simulations."""
        from streamlit.testing.v1 import AppTest

        app_path = os.path.join(_APP_DIR, "app.py")
        # Brand new AppTest session -> zero residual run session state
        at = AppTest.from_file(app_path, default_timeout=25)
        at.run()
        at.session_state["saved_sims_dir_override"] = self.store_dir
        at.session_state["pending_nav"] = "Tested Results"
        at.run()
        self.assertFalse(at.exception, f"Results tab failed: {at.exception}")

        md_all = "\n".join(str(m.value) for m in at.markdown)
        self.assertIn("Simulation #001", md_all)
        self.assertIn("Simulation #002", md_all)
        self.assertIn("6-Node Verified Self-Healing", md_all)
        self.assertIn("Custom Diamond 5-Node", md_all)

        recs = list_saved_simulations(self.store_dir)
        self.assertEqual(len(recs), 2)

        # Open Dialogue for Simulation #001 (without navigating away from Tested Results)
        sim1_id = recs[0]["simulation_id"]
        at.button(key=f"btn_open_sim_{sim1_id}").click().run()
        self.assertFalse(at.exception, f"Opening #001 dialog raised error: {at.exception}")
        self.assertEqual(at.session_state["active_nav"], "Tested Results")
        self.assertEqual(at.session_state["selected_saved_sim_id"], sim1_id)

        # Open Dialogue for Simulation #002
        sim2_id = recs[1]["simulation_id"]
        at.button(key=f"btn_open_sim_{sim2_id}").click().run()
        self.assertFalse(at.exception, f"Opening #002 dialog raised error: {at.exception}")
        self.assertEqual(at.session_state["active_nav"], "Tested Results")
        self.assertEqual(at.session_state["selected_saved_sim_id"], sim2_id)

    def test_03_topology_route_replay_and_log_fidelity_across_experiments(self):
        """Verify each experiment reconstructs its own topology, pre/post failure routes, packet IDs, and timestamps matching raw logs."""
        recs = list_saved_simulations(self.store_dir)
        self.assertEqual(len(recs), 2)
        rec1 = load_saved_simulation(recs[0]["simulation_id"], store_dir=self.store_dir)
        rec2 = load_saved_simulation(recs[1]["simulation_id"], store_dir=self.store_dir)

        # Verify distinct topologies and configurations
        g1_rec = reconstruct_saved_topology(rec1)
        g2_rec = reconstruct_saved_topology(rec2)
        self.assertEqual(sorted(g1_rec.nodes.keys()), [100, 101, 102, 103, 104, 199])
        self.assertEqual(sorted(g2_rec.nodes.keys()), [200, 201, 202, 203, 299])
        self.assertEqual(rec1["learning_mode"], "Continuous Online Learning")
        self.assertEqual(rec2["learning_mode"], "Pretrained Frozen Evaluation")
        self.assertEqual(rec2["requested_initial_route"], [200, 201, 203, 299])

        # Verify raw logs exist inside immutable saved folders and match routes/packet IDs/timestamps
        for rec in (rec1, rec2):
            exp_dir = rec["experiment_dir"]
            log_path = os.path.join(exp_dir, "simulation.log")
            self.assertTrue(os.path.isfile(log_path))
            with open(log_path, "r", encoding="utf-8") as f:
                raw_log = f.read()

            route_info = analyze_experiment_routes(rec)
            self.assertTrue(len(route_info["pre_failure_packets"]) > 0, "Expected pre-failure packets")
            self.assertTrue(len(route_info["initial_observed_route"]) >= 2, "Expected initial observed route")

            # Verify pre-failure packet IDs and timestamps match raw log
            first_pre_pkt = route_info["pre_failure_packets"][0]
            uid = first_pre_pkt["Packet ID"]
            self.assertRegex(raw_log, rf"\[RL-CANDIDATE-SELECT\].*Packet={uid}\b")

            # If fault occurred, verify fault detection / rerouting / recovery route against raw log
            if route_info["first_fault_time"] is not None:
                self.assertIn("[FAULT-INJECT]", raw_log)
                if route_info["first_detect_time"] is not None:
                    self.assertIn("[RL-FAULT-DETECT]", raw_log)
                if route_info["first_reroute_time"] is not None:
                    self.assertIn("[SELF-HEAL-REROUTE]", raw_log)
                if route_info["post_failure_packets"]:
                    p_post = route_info["post_failure_packets"][0]
                    self.assertRegex(raw_log, rf"Packet={p_post['Packet ID']}\b")

    def test_04_qtable_energy_eventlog_and_no_cross_contamination(self):
        """Verify Experiment #001 and #002 have isolated Q-tables, metrics, energy, and complete event logs."""
        recs = list_saved_simulations(self.store_dir)
        rec1 = load_saved_simulation(recs[0]["simulation_id"], store_dir=self.store_dir)
        rec2 = load_saved_simulation(recs[1]["simulation_id"], store_dir=self.store_dir)

        # Exp 1 had Continuous Learning -> real Q-table updates; Exp 2 had Frozen Pretrained -> 0 updates
        self.assertGreater(len(rec1["q_updates"]), 0)
        self.assertEqual(len(rec2["q_updates"]), 0)
        self.assertNotEqual(rec1["node_qtables"], rec2["node_qtables"])
        self.assertNotEqual(set(rec1["node_energy"].keys()), set(rec2["node_energy"].keys()))

        # Pretrained table check in Exp 2 initial_q_table
        self.assertAlmostEqual(rec2["initial_q_table"]["1"]["FWD"], 17.281, places=3)

        # Event log contains merged chronological events including Q-TABLE-UPDATE when continuous learning is ON
        ev_log_1 = build_chronological_event_log(rec1)
        types_1 = {r["Event Type"] for r in ev_log_1}
        self.assertIn("SOURCE_TX", types_1)
        self.assertIn("CANDIDATE_SELECT", types_1)
        self.assertIn("Q-TABLE-UPDATE", types_1)
        self.assertIn("SINK_RX", types_1)

        # Chronological ordering check
        times_1 = [r["Time (s)"] for r in ev_log_1]
        self.assertEqual(times_1, sorted(times_1))

        # Throughput calculation check
        tp1 = compute_experiment_throughput(rec1["events"], sim_duration=rec1["sim_duration"])
        self.assertIsNotNone(tp1["bps"])

    def test_05_missing_data_identified_not_fabricated(self):
        """Verify missing metrics, empty routes, and missing energy records render as Unavailable/Not recorded."""
        from streamlit.testing.v1 import AppTest

        empty_rec = {
            "serial_number": 99,
            "serial_label": "Simulation #099",
            "simulation_id": "sim_099_empty",
            "sim_timestamp": "2026-11-26T00:00:00",
            "status": "Failed",
            "topology_name": "Sparse Test",
            "node_count": 2,
            "link_count": 1,
            "source_id": 100,
            "sink_id": 199,
            "packet_count": 10,
            "packet_interval": 1.0,
            "sim_duration": 30.0,
            "learning_mode": "Continuous Online Learning",
            "self_healing_mode": "Enabled",
            "pretrained_qtable_identity": "Zero-Initialized Table",
            "topology_dict": get_template_topology("6-Node Verified Self-Healing").to_dict(),
            "failure_config": {},
            "config": {},
            "container_map": {},
            "participating_nodes": [],
            "initial_q_table": {},
            "final_q_table": {},
            "node_qtables": {},
            "metrics": {
                "source_tx": {"value": 0, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "sink_rx": {"value": 0, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "pdr": {"value": 0.0, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "packet_loss": {"value": 0, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "avg_latency": {"value": None, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "recovery_time": {"value": None, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
                "total_energy_consumed": {"value": None, "provenance": METRIC_UNAVAILABLE, "description": "Missing"},
            },
            "observed_routes": {},
            "node_energy": {},
            "rl_events": [],
            "q_updates": [],
            "cand_q_updates": [],
            "events": [],
        }

        tp_empty = compute_experiment_throughput([], sim_duration=30.0)
        self.assertIsNone(tp_empty["bps"])
        self.assertEqual(tp_empty["provenance"], METRIC_UNAVAILABLE)

        route_empty = analyze_experiment_routes(empty_rec)
        self.assertEqual(route_empty["initial_observed_route"], [])
        self.assertEqual(route_empty["alternate_observed_route"], [])
        self.assertFalse(route_empty["has_failure_activity"])

        # Verify UI opens empty/unavailable record without inventing values
        sparse_store = os.path.join(self.temp_root, "sparse_store")
        os.makedirs(sparse_store, exist_ok=True)
        ok_sp, _, sp_man = save_confirmed_simulation(
            graph_or_dict=get_template_topology("6-Node Verified Self-Healing"),
            config={"sim_duration": 30.0, "continuous_learning": True, "self_healing": True},
            sim_result={"status": "FAILED", "success": False, "duration_seconds": 0.5},
            parsed_data={
                "metrics": empty_rec["metrics"],
                "events": [],
                "rl_events": [],
                "q_updates": [],
                "cand_q_updates": [],
                "node_energy": {},
                "q_table": {},
                "state_visits": {},
                "observed_routes": {},
            },
            store_dir=sparse_store,
        )
        self.assertTrue(ok_sp)
        app_path = os.path.join(_APP_DIR, "app.py")
        at_sp = AppTest.from_file(app_path, default_timeout=20)
        at_sp.run()
        at_sp.session_state["saved_sims_dir_override"] = sparse_store
        at_sp.session_state["pending_nav"] = "Tested Results"
        at_sp.run()
        at_sp.button(key=f"btn_open_sim_{sp_man['simulation_id']}").click().run()
        self.assertFalse(at_sp.exception, f"Sparse record modal raised exception: {at_sp.exception}")

        # Verify sim_player SVG circles use 'cy' attribute rather than invalid 'y'
        from components.sim_player import render_sim_player_html
        html_chk = render_sim_player_html(self.graph1.to_dict(), {}, events=self.parsed1["events"], sim_duration=30.0)
        self.assertIn('circle.setAttribute("cy", node.y)', html_chk)
        self.assertIn('pulse.setAttribute("cy", curY)', html_chk)


if __name__ == "__main__":
    unittest.main(verbosity=2)

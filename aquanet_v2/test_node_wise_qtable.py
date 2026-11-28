"""
test_node_wise_qtable.py - Real NS-3 End-to-End Verification for Node-Wise Live Q-Table & Simplified Simulation Page.
"""

import os
import re
import sys
import tempfile
import shutil
import unittest

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from models.uwsn_graph import get_template_topology
from utils.ns3_runner import run_ns3_simulation
from utils.ns3_results_parser import parse_and_save_run_artifacts
from views.simulation import (
    build_container_index_to_node_id_map,
    resolve_q_update_node_id,
    get_participating_q_nodes,
    build_node_q_table_and_latest_update,
    build_reference_state_table_rows,
    ACTION_COLS_MAP
)


class TestNodeWiseLiveQTable(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_nodewise_q_")
        self.graph = get_template_topology("6-Node Verified Self-Healing")
        self.graph.failure_config.failed_nodes = [101]
        self.graph.failure_config.failure_time = 12.0

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_real_ns3_node_wise_q_tables_and_log_fidelity(self):
        """
        Run a real NS-3 simulation with Continuous Online Learning and verify:
        1. Multiple participating nodes are dynamically discovered.
        2. Container indices in [Q-TABLE-UPDATE] resolve to actual sensor IDs (100, 101, 102, 103, 104).
        3. Each node builds its own isolated 16x3 Q-table matching exact NS-3 log lines.
        4. Switching between nodes displays distinct individual Q-tables and updates.
        """
        cfg = {
            "sim_duration": 45.0,
            "seed": 10,
            "traffic_load": "normal",
            "packet_count": 30,
            "packet_interval": 1.0,
            "source_node_id": 100,
            "sink_node_id": 199,
            "initial_route_mode": "auto",
            "self_healing": True,
            "continuous_learning": True,
            "rl_weight": 0.08,
            "use_16_states": True
        }

        res = run_ns3_simulation(
            topology=self.graph,
            config=cfg,
            run_label="test_nodewise_q",
            output_base_dir=self.temp_dir
        )
        self.assertTrue(res["success"], res.get("message"))
        out_dir = res["output_dir"]
        log_path = res["log_path"]

        ok_p, msg_p, parsed = parse_and_save_run_artifacts(out_dir)
        self.assertTrue(ok_p, msg_p)

        container_map = build_container_index_to_node_id_map(graph=self.graph, output_dir=out_dir)
        q_updates = parsed.get("q_updates", [])
        events = parsed.get("events", [])
        self.assertGreater(len(q_updates), 0, "Expected real [Q-TABLE-UPDATE] events from NS-3")

        # 1. Multiple participating nodes dynamically populated
        participating = get_participating_q_nodes(self.graph, container_map, q_updates, events)
        self.assertEqual(participating, [100, 101, 102, 103, 104])

        # Verify raw [Q-TABLE-UPDATE] lines from raw simulation.log match our parsed values per node
        with open(log_path, "r", encoding="utf-8") as f:
            raw_log = f.read()

        # Find nodes that actually received updates
        nodes_with_updates = []
        tables_by_node = {}
        latest_by_node = {}
        for nid in participating:
            q_mat, latest_up, n_ups = build_node_q_table_and_latest_update(
                target_node_id=nid,
                q_updates=q_updates,
                container_map=container_map,
                graph=self.graph,
                init_table=None
            )
            self.assertEqual(len(q_mat), 16, f"Node {nid} Q-table must contain all 16 states")
            for s in range(16):
                self.assertIn("FWD", q_mat[s])
                self.assertIn("DEF", q_mat[s])
                self.assertIn("AVD", q_mat[s])
            tables_by_node[nid] = q_mat
            latest_by_node[nid] = latest_up
            if n_ups:
                nodes_with_updates.append(nid)

        self.assertGreaterEqual(len(nodes_with_updates), 2, "Expected at least 2 distinct nodes with Q-table updates")

        # Verify exact match with NS-3 raw log for each node's latest update
        inv_map = {v: k for k, v in container_map.items()}
        act_short = {0: "FWD", 1: "DEF", 2: "AVD"}
        for nid in nodes_with_updates:
            latest = latest_by_node[nid]
            c_idx = inv_map[nid]
            # Confirm raw log contains exact line for container index c_idx
            pat = (
                rf"\[Q-TABLE-UPDATE\]\s+Time=[0-9\.]+s?\s+Node={c_idx}\s+"
                rf"State={latest['state']}\s+Action={latest['action']}\s+"
                rf"Reward={re.escape(str(latest['reward']).rstrip('0').rstrip('.') if '.' in str(latest['reward']) else str(latest['reward']))}"
            )
            self.assertRegex(raw_log, pat)

            # Confirm the node's reconstructed cell equals latest['new_q']
            s_id = latest["state"]
            a_col = act_short[latest["action"]]
            self.assertAlmostEqual(tables_by_node[nid][s_id][a_col], latest["new_q"], places=4)

        # Verify distinct tables across participating nodes (not identical/combined)
        n_a, n_b = nodes_with_updates[0], nodes_with_updates[1]
        self.assertNotEqual(tables_by_node[n_a], tables_by_node[n_b])

        # Verify node 100 maps from container idx 0 and node 101 from container idx 1
        self.assertEqual(resolve_q_update_node_id(0, container_map, self.graph), 100)
        self.assertEqual(resolve_q_update_node_id(1, container_map, self.graph), 101)
        self.assertEqual(ACTION_COLS_MAP[0], "FORWARD")
        self.assertEqual(ACTION_COLS_MAP[1], "DEFER")
        self.assertEqual(ACTION_COLS_MAP[2], "AVOID")

    def test_02_reference_state_table_formula(self):
        """Verify all 16 reference states match state = (faultLevel * 8) + (energyLevel * 2) + progressLevel."""
        rows = build_reference_state_table_rows()
        self.assertEqual(len(rows), 16)
        for idx, r in enumerate(rows):
            self.assertEqual(r["State"], idx)
            expected_fault = idx // 8
            expected_energy = (idx % 8) // 2
            expected_prog = idx % 2
            self.assertTrue(r["Fault Level"].startswith(str(expected_fault)))
            self.assertTrue(r["Energy Level"].startswith(str(expected_energy)))
            self.assertTrue(r["Progress Level"].startswith(str(expected_prog)))

    def test_03_streamlit_apptest_simulation_layout_and_node_switch(self):
        """Verify Simulation page renders clean 4-section layout and node-wise Q-table switching via AppTest."""
        from streamlit.testing.v1 import AppTest

        # Inject a small authentic log-parsed payload into session state and verify UI behavior
        cfg = {
            "sim_duration": 35.0,
            "seed": 10,
            "traffic_load": "normal",
            "packet_count": 15,
            "packet_interval": 1.0,
            "source_node_id": 100,
            "sink_node_id": 199,
            "initial_route_mode": "auto",
            "self_healing": True,
            "continuous_learning": True,
            "rl_weight": 0.08,
            "use_16_states": True
        }
        res = run_ns3_simulation(
            topology=self.graph,
            config=cfg,
            run_label="test_ui_layout",
            output_base_dir=self.temp_dir
        )
        self.assertTrue(res["success"], res.get("message"))
        ok_p, msg_p, parsed = parse_and_save_run_artifacts(res["output_dir"])
        self.assertTrue(ok_p, msg_p)

        app_path = os.path.join(_APP_DIR, "app.py")
        at = AppTest.from_file(app_path, default_timeout=15)
        at.run()
        at.session_state["pending_nav"] = "Simulation"
        at.session_state["network_graph"] = self.graph
        at.session_state["last_sim_result"] = res
        at.session_state["last_parsed_data"] = parsed
        at.session_state["last_run_config"] = cfg
        at.run()
        self.assertFalse(at.exception, f"Simulation page raised exception: {at.exception}")

        # Verify section titles appear in exact order
        subheaders = [str(s.value) for s in at.subheader]
        self.assertEqual(
            subheaders,
            [
                "1. Live Network Simulation",
                "2. Live Q-table — Node-wise View",
                "3. Latest Q-value Update",
                "4. Reference State Table"
            ]
        )

        # Verify participating nodes selector contains all nodes and switches cleanly with integer node ID 103
        sel = at.selectbox(key="qtable_node_selector_post")
        opt_strs = list(sel.options)
        for req_nid in (100, 101, 102, 103, 104):
            self.assertTrue(
                any(s.startswith(f"Node {req_nid} ") for s in opt_strs),
                f"Node {req_nid} missing from selector options: {opt_strs}"
            )

        sel.set_value(103).run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["qtable_selected_node_id"], 103)

        # Verify Latest Q-value Update metrics show Node 103
        metric_map = {str(m.label): str(m.value) for m in at.metric}
        self.assertEqual(metric_map.get("Node ID"), "Node 103")
        self.assertIn("State", metric_map)
        self.assertIn("Action", metric_map)
        self.assertIn("Old Q-value", metric_map)
        self.assertIn("Reward", metric_map)
        self.assertIn("New Q-value", metric_map)
        self.assertIn("Delta Q", metric_map)

        # Verify no illustrative/dummy labels remain
        all_markdown = " ".join(str(m.value) for m in at.markdown)
        self.assertNotIn("Q-Table Evolution Scrubber", all_markdown)
        self.assertNotIn("Candidate Updates", all_markdown)


if __name__ == "__main__":
    unittest.main(verbosity=2)

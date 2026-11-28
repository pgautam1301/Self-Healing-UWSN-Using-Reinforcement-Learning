"""
test_live_qtable.py - Comprehensive Unit and Integration Test Suite for Step 8.1.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Real-Time Q-Learning Monitoring & Live State Streaming Tests
"""

import os
import sys
import time
import tempfile
import shutil
import unittest
from unittest.mock import patch, MagicMock

# Ensure aquanet_v2 is in sys.path
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

from models.uwsn_graph import NetworkGraph, get_template_topology
from utils.ns3_results_parser import (
    NS3LogParser,
    reconstruct_q_table_from_updates
)
from utils.ns3_runner import (
    start_ns3_simulation_async,
    cancel_simulation,
    run_ns3_simulation,
    get_active_run_context,
    get_simulation_status,
    STATUS_STARTING,
    STATUS_RUNNING,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_CANCELLED,
    STATUS_TIMEOUT
)
from views.simulation import (
    DEFAULT_PRETRAINED_QTABLE_PATH,
    load_pretrained_q_table_dict
)


class TestLiveQTableMonitoring(unittest.TestCase):
    """Test suite covering authentic real-time Q-learning monitoring in AquaNet v2."""

    def setUp(self):
        self.parser = NS3LogParser()
        self.temp_dir = tempfile.mkdtemp(prefix="test_live_q_")
        self.graph = get_template_topology("6-Node Verified Self-Healing")

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_parse_q_table_update_all_fields(self):
        """Test 1: Verify parsing of authentic [Q-TABLE-UPDATE] with all fields."""
        log_line = (
            "[Q-TABLE-UPDATE] Time=12.34s Node=101 State=12 Action=0 Reward=7.50 "
            "NextState=14 OldQ=1.234 NewQ=1.859 DeltaQ=0.625 CumReward=15.00 TotalUpdates=5\n"
        )
        res = self.parser.parse(log_line)
        updates = res.get("q_updates", [])
        self.assertEqual(len(updates), 1)

        u = updates[0]
        self.assertAlmostEqual(u["time"], 12.34)
        self.assertEqual(u["node_id"], 101)
        self.assertEqual(u["state"], 12)
        self.assertEqual(u["action"], 0)
        self.assertAlmostEqual(u["reward"], 7.50)
        self.assertEqual(u["next_state"], 14)
        self.assertAlmostEqual(u["old_q"], 1.234)
        self.assertAlmostEqual(u["new_q"], 1.859)
        self.assertAlmostEqual(u["delta_q"], 0.625)
        self.assertAlmostEqual(u["cumulative_reward"], 15.00)
        self.assertEqual(u["total_updates"], 5)

    def test_02_parse_q_table_update_negative_values(self):
        """Test 2: Verify parsing of [Q-TABLE-UPDATE] with negative rewards and negative Q-values."""
        log_line = (
            "[Q-TABLE-UPDATE] Time=28.50s Node=101 State=7 Action=2 Reward=-8.00 "
            "NextState=3 OldQ=-1.500 NewQ=-2.150 DeltaQ=-0.650 CumReward=-24.00 TotalUpdates=8\n"
        )
        res = self.parser.parse(log_line)
        updates = res.get("q_updates", [])
        self.assertEqual(len(updates), 1)

        u = updates[0]
        self.assertAlmostEqual(u["reward"], -8.00)
        self.assertAlmostEqual(u["old_q"], -1.500)
        self.assertAlmostEqual(u["new_q"], -2.150)
        self.assertAlmostEqual(u["delta_q"], -0.650)
        self.assertAlmostEqual(u["cumulative_reward"], -24.00)

    def test_03_map_action_ids(self):
        """Test 3: Map action IDs (0 -> FWD, 1 -> DEF, 2 -> AVD)."""
        updates = [
            {"node_id": 101, "state": 0, "action": 0, "new_q": 1.1},
            {"node_id": 101, "state": 0, "action": 1, "new_q": 2.2},
            {"node_id": 101, "state": 0, "action": 2, "new_q": 3.3}
        ]
        table = reconstruct_q_table_from_updates(updates, node_id=101)
        self.assertAlmostEqual(table[0]["FWD"], 1.1)
        self.assertAlmostEqual(table[0]["DEF"], 2.2)
        self.assertAlmostEqual(table[0]["AVD"], 3.3)

    def test_04_reconstruct_q_table_chronological_application(self):
        """Test 4: Reconstruct Q-table with multiple updates to the same cell."""
        updates = [
            {"node_id": 101, "state": 12, "action": 0, "new_q": 1.5},
            {"node_id": 101, "state": 12, "action": 0, "new_q": 2.1},
            {"node_id": 101, "state": 12, "action": 0, "new_q": 2.85}
        ]
        table = reconstruct_q_table_from_updates(updates, node_id=101)
        self.assertAlmostEqual(table[12]["FWD"], 2.85)

    def test_05_reconstruct_q_table_multi_node_separation(self):
        """Test 5: Reconstruct Q-table with multi-node separation (Node 101 vs Node 102)."""
        updates = [
            {"node_id": 101, "state": 4, "action": 1, "new_q": 3.5},
            {"node_id": 102, "state": 4, "action": 1, "new_q": 8.0}
        ]
        table_101 = reconstruct_q_table_from_updates(updates, node_id=101)
        table_102 = reconstruct_q_table_from_updates(updates, node_id=102)

        self.assertAlmostEqual(table_101[4]["DEF"], 3.5)
        self.assertAlmostEqual(table_102[4]["DEF"], 8.0)

    def test_06_handle_incomplete_log_lines(self):
        """Test 6: Handle incomplete log lines without crash (robust against partial streaming writes)."""
        partial_log = (
            "[SOURCE-TX] PacketUID=1 Size=40 Time=2.0s\n"
            "[Q-TABLE-UPDATE] Time=12.34s Node=101 State=12 Action=0 Rew\n"
            "[CAND-Q-UPDATE] Time=15.0s Node=101 CandState=2 OldQ=\n"
            "[Q-TABLE-UPDATE] Time=14.00s Node=101 State=5 Action=1 Reward=6.0 NextState=7 OldQ=1.0 NewQ=1.5 DeltaQ=0.5 CumReward=6.0 TotalUpdates=1\n"
        )
        res = self.parser.parse(partial_log)
        updates = res.get("q_updates", [])
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["state"], 5)

    def test_07_reconstruct_q_table_incremental_vs_complete(self):
        """Test 7: Reconstruct Q-table after reading partial log followed by complete log."""
        part1 = (
            "[Q-TABLE-UPDATE] Time=10.0s Node=101 State=1 Action=0 Reward=5.0 NextState=2 OldQ=0.0 NewQ=0.5 DeltaQ=0.5 CumReward=5.0 TotalUpdates=1\n"
        )
        part2 = (
            part1 +
            "[Q-TABLE-UPDATE] Time=15.0s Node=101 State=1 Action=0 Reward=5.0 NextState=3 OldQ=0.5 NewQ=0.95 DeltaQ=0.45 CumReward=10.0 TotalUpdates=2\n"
        )
        res1 = self.parser.parse(part1)
        res2 = self.parser.parse(part2)

        t1 = reconstruct_q_table_from_updates(res1["q_updates"], node_id=101)
        self.assertAlmostEqual(t1[1]["FWD"], 0.5)

        t2 = reconstruct_q_table_from_updates(res2["q_updates"], node_id=101)
        self.assertAlmostEqual(t2[1]["FWD"], 0.95)

    def test_08_frozen_evaluation_load_qtable_path_set(self):
        """Test 8: Verify authentic pretrained Q-table exists and loads properly."""
        self.assertTrue(os.path.isfile(DEFAULT_PRETRAINED_QTABLE_PATH))
        table = load_pretrained_q_table_dict(DEFAULT_PRETRAINED_QTABLE_PATH)
        self.assertEqual(len(table), 16)
        # Check that pretrained table contains non-zero entries
        has_nonzero = any(v != 0.0 for s in table.values() for v in s.values())
        self.assertTrue(has_nonzero, "Pretrained Q-table should have non-zero values.")

    def test_09_frozen_evaluation_missing_file_handling(self):
        """Test 9: Verify missing pretrained file handling returns safe default."""
        table = load_pretrained_q_table_dict("C:/non_existent_file_xyz.txt")
        self.assertEqual(len(table), 16)
        for s in table.values():
            self.assertEqual(s["FWD"], 0.0)
            self.assertEqual(s["DEF"], 0.0)
            self.assertEqual(s["AVD"], 0.0)

    def test_10_async_runner_lifecycle(self):
        """Test 10: Asynchronous runner lifecycle (spawns, streams, and completes)."""
        mock_output = (
            "[CUSTOM-TOPO-LOADED] Loaded 6 nodes\n"
            "[SOURCE-TX] PacketUID=1 Size=40 Time=2.0s\n"
            "[Q-TABLE-UPDATE] Time=2.5s Node=101 State=0 Action=0 Reward=5.0 NextState=1 OldQ=0.0 NewQ=0.5 DeltaQ=0.5 CumReward=5.0 TotalUpdates=1\n"
            "[SINK-RX] PacketUID=1 Bytes=40 Time=3.5s\n"
        )

        with patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.pid = 9999
            # Mock stdout line-by-line reading
            lines = mock_output.splitlines(keepends=True)
            def make_readline(line_list):
                it = iter(line_list)
                def _rl():
                    try:
                        return next(it)
                    except StopIteration:
                        return ""
                return _rl
            mock_proc.stdout.readline.side_effect = make_readline(lines)
            mock_proc.stdout.read.return_value = ""
            mock_proc.poll.return_value = 0
            mock_popen.return_value = mock_proc

            ok, msg, ctx = start_ns3_simulation_async(
                topology=self.graph,
                config={"sim_duration": 60.0, "seed": 10},
                output_base_dir=self.temp_dir,
                skip_wsl_check=True
            )

            self.assertTrue(ok)
            self.assertIsNotNone(ctx)
            # Wait for background thread to complete
            if ctx.thread:
                ctx.thread.join(timeout=3.0)

            self.assertEqual(ctx.status, STATUS_COMPLETED)
            self.assertEqual(ctx.exit_code, 0)
            self.assertTrue(os.path.isfile(ctx.log_path))

            # Verify log lines were written
            with open(ctx.log_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("[Q-TABLE-UPDATE]", content)

    def test_11_async_runner_cancellation(self):
        """Test 11: Asynchronous runner cancel_simulation() terminates cleanly."""
        with patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.pid = 8888
            mock_proc.stdout.readline.side_effect = lambda: time.sleep(0.05) or "test line\n"
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            ok, msg, ctx = start_ns3_simulation_async(
                topology=self.graph,
                config={"sim_duration": 60.0, "seed": 10},
                output_base_dir=self.temp_dir,
                skip_wsl_check=True
            )

            self.assertTrue(ok)
            time.sleep(0.1)

            # Cancel simulation
            cancel_ok = cancel_simulation(ctx.run_id)
            self.assertTrue(cancel_ok)

            if ctx.thread:
                ctx.thread.join(timeout=2.0)

            self.assertEqual(ctx.status, STATUS_CANCELLED)
            self.assertTrue(mock_proc.terminate.called or mock_proc.kill.called)

    def test_12_synchronous_runner_backward_compatibility(self):
        """Test 12: Synchronous run_ns3_simulation() remains functional and backward-compatible."""
        mock_output = (
            "[CUSTOM-TOPO-LOADED] Loaded 6 nodes\n"
            "[SOURCE-TX] PacketUID=1 Size=40 Time=2.0s\n"
            "[SINK-RX] PacketUID=1 Bytes=40 Time=3.5s\n"
        )
        with patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.communicate.return_value = (mock_output, None)
            mock_proc.returncode = 0
            mock_popen.return_value = mock_proc

            res = run_ns3_simulation(
                topology=self.graph,
                output_base_dir=self.temp_dir,
                skip_wsl_check=True
            )
            self.assertTrue(res["success"])
            self.assertEqual(res["status"], "SUCCESS")
            self.assertEqual(res["exit_code"], 0)
            self.assertIn("[SOURCE-TX]", res["stdout"])

    def test_13_reconstructed_q_table_matches_diagnostics(self):
        """Test 13: Verify reconstructed Q-table matches known values."""
        updates = [
            {"node_id": 101, "state": 0, "action": 0, "new_q": 4.5},
            {"node_id": 101, "state": 1, "action": 1, "new_q": -2.0},
            {"node_id": 101, "state": 15, "action": 2, "new_q": 1.25}
        ]
        reconstructed = reconstruct_q_table_from_updates(updates, node_id=101)
        self.assertAlmostEqual(reconstructed[0]["FWD"], 4.5)
        self.assertAlmostEqual(reconstructed[1]["DEF"], -2.0)
        self.assertAlmostEqual(reconstructed[15]["AVD"], 1.25)
        # Unupdated cell should remain 0.0
        self.assertAlmostEqual(reconstructed[5]["FWD"], 0.0)

    def test_14_candidate_q_updates_parsing(self):
        """Test 14: Verify parsing of [CAND-Q-UPDATE] lines."""
        log_line = (
            "[CAND-Q-UPDATE] Time=5.12s Node=101 CandState=1 OldQ=0.500 NewQ=0.725 "
            "Neighbor=102 OldNeighborQ=1.200 NewNeighborQ=1.450 Reward=2.50\n"
        )
        res = self.parser.parse(log_line)
        cand_updates = res.get("cand_q_updates", [])
        self.assertEqual(len(cand_updates), 1)

        c = cand_updates[0]
        self.assertAlmostEqual(c["time"], 5.12)
        self.assertEqual(c["node_id"], 101)
        self.assertEqual(c["cand_state"], 1)
        self.assertAlmostEqual(c["old_q"], 0.500)
        self.assertAlmostEqual(c["new_q"], 0.725)
        self.assertEqual(c["neighbor_id"], 102)
        self.assertAlmostEqual(c["old_neighbor_q"], 1.200)
        self.assertAlmostEqual(c["new_neighbor_q"], 1.450)
        self.assertAlmostEqual(c["reward"], 2.50)


if __name__ == "__main__":
    unittest.main(verbosity=2)

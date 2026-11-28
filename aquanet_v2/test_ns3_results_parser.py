"""
test_ns3_results_parser.py - Unit Test Suite for AquaNet v2 NS-3 Results Parser.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
"""

import os
import sys
import json
import shutil
import tempfile
import unittest

# Ensure aquanet_v2 is in sys.path
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

from utils.ns3_results_parser import (
    NS3LogParser,
    parse_and_save_run_artifacts,
    METRIC_REPORTED,
    METRIC_CALCULATED,
    METRIC_UNAVAILABLE
)

_PROJECT_ROOT = os.path.dirname(_TEST_DIR)
_SAMPLE_LOG_PATH = os.path.join(
    _PROJECT_ROOT,
    "results_p10_recovery",
    "dashboard_runs",
    "run_20261116_012851_demo_frozen_eval_p10_4_5",
    "simulation.log"
)


class TestNS3ResultsParser(unittest.TestCase):
    """Test suite for NS-3 output log and event trace parser."""

    def setUp(self):
        self.parser = NS3LogParser()
        self.temp_dir = tempfile.mkdtemp(prefix="test_parser_runs_")

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_parse_real_simulation_log_file(self):
        """Verify parser accurately extracts metrics and events from a real NS-3 log file."""
        if not os.path.isfile(_SAMPLE_LOG_PATH):
            self.skipTest(f"Sample log file not found at '{_SAMPLE_LOG_PATH}'")

        res = self.parser.parse(_SAMPLE_LOG_PATH, run_id="sample_frozen_eval")

        # 1. Run info
        run_info = res["run_info"]
        self.assertEqual(run_info["scenario"], "custom")
        self.assertEqual(run_info["seed"], 10)
        self.assertEqual(run_info["rl_weight"], 0.08)
        self.assertEqual(run_info["state_model"], "16-STATE")
        self.assertFalse(run_info["continuous_learning"])

        # 2. Key Metrics
        m = res["metrics"]
        self.assertEqual(m["source_tx"]["value"], 26)
        self.assertEqual(m["sink_rx"]["value"], 25)
        self.assertEqual(m["pdr"]["value"], 96.15)
        self.assertEqual(m["packet_loss"]["value"], 1)

        # 3. Latency
        self.assertIsNotNone(m["avg_latency"]["value"])
        self.assertGreater(m["avg_latency"]["value"], 0.0)
        self.assertEqual(m["avg_latency"]["provenance"], METRIC_CALCULATED)

        # 4. Injected failure and recovery time
        self.assertIsNotNone(m["injected_failure"]["time"])
        self.assertEqual(m["injected_failure"]["time"], 25.0)
        self.assertEqual(m["injected_failure"]["node_id"], 101)
        self.assertIsNotNone(m["recovery_time"]["value"])
        self.assertGreater(m["recovery_time"]["value"], 0.0)

        # 5. Energy report
        self.assertIsNotNone(m["total_energy_consumed"]["value"])
        self.assertAlmostEqual(m["total_energy_consumed"]["value"], 37.744, places=2)
        self.assertEqual(len(res["node_energy"]), 6)

        # 6. Events extracted
        self.assertGreater(len(res["events"]), 50)
        self.assertGreater(len(res["rl_events"]), 0)

        # 7. Q-table values
        self.assertIn(1, res["q_table"])
        self.assertAlmostEqual(res["q_table"][1]["FWD"], 17.281, places=2)

    def test_02_chronological_event_ordering(self):
        """Verify all extracted trace events are strictly ordered by simulation time."""
        if not os.path.isfile(_SAMPLE_LOG_PATH):
            self.skipTest("Sample log file not found")

        res = self.parser.parse(_SAMPLE_LOG_PATH)
        events = res["events"]
        self.assertTrue(len(events) > 1)

        for i in range(len(events) - 1):
            self.assertLessEqual(
                events[i]["time"],
                events[i + 1]["time"],
                f"Event {i} time ({events[i]['time']}) > Event {i+1} time ({events[i+1]['time']})"
            )

    def test_03_synthetic_fixture_event_markers(self):
        """Verify each specific event marker parser on a controlled synthetic fixture."""
        synthetic_log = """
[SIM-MODE] Scenario=custom ContinuousLearning=TRUE RLWeight=0.15 StateModel=16-STATE Traffic=normal Run=42
[SOURCE-TX] PacketUID=10 Size=154 Time=2.0s
[RL-CANDIDATE-SELECT] Time=2.1 Node=100 Packet=10 Mode=NORMAL CandidatesEvaluated=2 Selected=101 SelectedRLScore=0.9234
DEBUG FEEDBACK: CurrentNode=100 Forwarder=100 Packet=10 Status=1
[ENV-REWARD] Time=2.3 Node=0 State=1 Action=0 Reward=2.0 NextState=1 CumReward=2.0 TotalEvents=1 Mode=CONTINUOUS
[SINK-RX] PacketUID=10 Bytes=154 Time=3.2s
*** [FAULT-INJECT] Time=10.0s Failing NodeAddr=101 ***
RL ACK Timeout: Node=100 Packet=11 Action=0 Penalty=-8 ConsecutiveTimeouts=1
[RL-FAULT-DETECT] Time=11.5 Node=100 FailedNeighbor=101 ConsecutiveTimeouts=2
[SELF-HEAL-REROUTE] Time=11.5 Node=100 Packet=11 FailedNeighbor=101 EvaluatedRemaining=1 NewNextHop=102 AltRLScore=0.88
[SOURCE-TX] PacketUID=11 Size=154 Time=10.5s
[SINK-RX] PacketUID=11 Bytes=154 Time=12.5s
[VERIFY-SUMMARY] Scenario=custom SelfHealing=ON SourceTX=2 SinkRX=2 PreFailRX=1 PostFail1RX=1 PostFail2RX=0
Total Network Energy Consumed: 15.50 J
"""
        res = self.parser.parse(synthetic_log)
        events = res["events"]
        ev_types = [e["event_type"] for e in events]

        self.assertIn("SOURCE_TX", ev_types)
        self.assertIn("CANDIDATE_SELECT", ev_types)
        self.assertIn("ACK_RECV", ev_types)
        self.assertIn("SINK_RX", ev_types)
        self.assertIn("FAULT_INJECT", ev_types)
        self.assertIn("ACK_TIMEOUT", ev_types)
        self.assertIn("FAULT_DETECT", ev_types)
        self.assertIn("SELF_HEAL_REROUTE", ev_types)

        # Check recovery time: Fault at 10.0s, first post-fail delivery is Packet 11 at 12.5s -> 2.5s
        m = res["metrics"]
        self.assertEqual(m["source_tx"]["value"], 2)
        self.assertEqual(m["sink_rx"]["value"], 2)
        self.assertEqual(m["pdr"]["value"], 100.0)
        self.assertEqual(m["recovery_time"]["value"], 2.5)
        self.assertEqual(m["total_energy_consumed"]["value"], 15.50)

    def test_04_latency_calculation_matching_uids(self):
        """Verify end-to-end latency is correctly calculated from matched packet UIDs."""
        synthetic_log = """
[SOURCE-TX] PacketUID=1 Size=100 Time=1.0s
[SOURCE-TX] PacketUID=2 Size=100 Time=3.0s
[SINK-RX] PacketUID=1 Bytes=100 Time=1.5s
[SINK-RX] PacketUID=2 Bytes=100 Time=3.9s
"""
        res = self.parser.parse(synthetic_log)
        lat = res["metrics"]["avg_latency"]
        self.assertEqual(lat["provenance"], METRIC_CALCULATED)
        # Latency for pkt 1: 1.5 - 1.0 = 0.5s
        # Latency for pkt 2: 3.9 - 3.0 = 0.9s
        # Mean: (0.5 + 0.9) / 2 = 0.7s
        self.assertAlmostEqual(lat["value"], 0.7, places=3)
        self.assertAlmostEqual(lat["min"], 0.5, places=3)
        self.assertAlmostEqual(lat["max"], 0.9, places=3)

    def test_05_empty_log_handling(self):
        """Verify parser handles empty strings gracefully without throwing exceptions."""
        res = self.parser.parse("")
        self.assertEqual(res["metrics"]["source_tx"]["value"], 0)
        self.assertEqual(res["metrics"]["sink_rx"]["value"], 0)
        self.assertEqual(res["metrics"]["pdr"]["value"], 0.0)
        self.assertIsNone(res["metrics"]["avg_latency"]["value"])
        self.assertEqual(len(res["events"]), 0)
        self.assertTrue(len(res["warnings"]) > 0)

    def test_06_malformed_and_garbage_lines_handled(self):
        """Verify parser ignores random garbage and malformed markers without crashing."""
        garbage_log = """
Random junk preamble
[SOURCE-TX] Malformed missing packet uid
Warning: unknown device parameter
[SINK-RX] Bad packet syntax
Some other noise
"""
        res = self.parser.parse(garbage_log)
        self.assertIsInstance(res, dict)
        self.assertEqual(res["metrics"]["source_tx"]["value"], 0)
        self.assertEqual(res["metrics"]["sink_rx"]["value"], 0)

    def test_07_parse_and_save_run_artifacts(self):
        """Verify reading a run directory, parsing simulation.log, and saving artifacts."""
        if not os.path.isfile(_SAMPLE_LOG_PATH):
            self.skipTest("Sample log file not found")

        # Copy sample log into temporary test run directory
        sample_run_dir = os.path.join(self.temp_dir, "run_test_sample")
        os.makedirs(sample_run_dir, exist_ok=True)
        dest_log = os.path.join(sample_run_dir, "simulation.log")
        shutil.copyfile(_SAMPLE_LOG_PATH, dest_log)

        ok, msg, res = parse_and_save_run_artifacts(sample_run_dir)
        self.assertTrue(ok, f"Failed: {msg}")

        # Verify parsed_metrics.json created
        metrics_file = os.path.join(sample_run_dir, "parsed_metrics.json")
        self.assertTrue(os.path.isfile(metrics_file))
        with open(metrics_file, "r") as f:
            m_data = json.load(f)
        self.assertEqual(m_data["pdr"], 96.15)
        self.assertEqual(m_data["source_tx"], 26)
        self.assertEqual(m_data["sink_rx"], 25)

        # Verify trace_events.json created
        trace_file = os.path.join(sample_run_dir, "trace_events.json")
        self.assertTrue(os.path.isfile(trace_file))
        with open(trace_file, "r") as f:
            t_data = json.load(f)
        self.assertGreater(t_data["event_count"], 50)
        self.assertIn("events", t_data)
        self.assertIn("node_energy", t_data)

        # Verify raw simulation.log was NOT modified or deleted
        self.assertTrue(os.path.isfile(dest_log))
        self.assertEqual(os.path.getsize(dest_log), os.path.getsize(_SAMPLE_LOG_PATH))

    def test_08_json_serializable(self):
        """Verify the full parser output dictionary is completely JSON-serializable."""
        if not os.path.isfile(_SAMPLE_LOG_PATH):
            self.skipTest("Sample log file not found")

        res = self.parser.parse(_SAMPLE_LOG_PATH)
        json_str = json.dumps(res, indent=2)
        self.assertIsInstance(json_str, str)
        self.assertIn("pdr", json_str.lower())
        self.assertIn("events", json_str.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)

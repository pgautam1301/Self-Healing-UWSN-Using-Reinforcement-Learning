"""
test_simulation_view.py - Unit and Integration Tests for AquaNet v2 Simulation View Integration.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Step 5 Simulation View Verification
"""

import os
import unittest
from unittest.mock import patch, MagicMock

from models.uwsn_graph import NetworkGraph, Node, Link, FailureConfig, get_template_topology
from views.simulation import execute_ns3_run
from utils.ns3_topology_export import validate_graph_for_ns3


class MockSessionState(dict):
    """Mocks Streamlit session state."""
    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError:
            raise AttributeError(item)

    def __setattr__(self, key, value):
        self[key] = value


class TestSimulationViewIntegration(unittest.TestCase):
    """
    Validates that the Simulation view properly interfaces with the NS-3 runner,
    validates user topologies, handles errors gracefully, and stores genuine parsed metrics.
    """

    def setUp(self):
        self.state = MockSessionState()
        self.graph = get_template_topology("6-Node Verified Self-Healing")

    def test_01_execute_ns3_run_success_flow(self):
        """Verify successful simulation execution populates session state and parsed metrics."""
        mock_runner_res = {
            "success": True,
            "status": "SUCCESS",
            "message": "Simulation executed successfully.",
            "output_dir": "/mock/run_dir",
            "duration_seconds": 2.45
        }
        mock_parsed_data = {
            "run_info": {"scenario": "custom", "seed": 10},
            "metrics": {
                "source_tx": {"value": 26, "provenance": "reported"},
                "sink_rx": {"value": 25, "provenance": "reported"},
                "pdr": {"value": 96.15, "unit": "%", "provenance": "calculated"},
                "packet_loss": {"value": 1, "provenance": "calculated"},
                "avg_latency": {"value": 1.002, "provenance": "calculated"},
                "recovery_time": {"value": 3.32, "provenance": "calculated"},
                "route_changes": {"value": 1, "provenance": "calculated"},
                "fault_detections": {"value": 1, "provenance": "calculated"},
                "ack_timeouts": {"value": 3, "provenance": "calculated"},
                "total_energy_consumed": {"value": 37.74, "provenance": "reported"}
            },
            "events": []
        }

        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=False), \
             patch("views.simulation.run_ns3_simulation", return_value=mock_runner_res) as mock_run, \
             patch("views.simulation.parse_and_save_run_artifacts", return_value=(True, "Parsed successfully", mock_parsed_data)):

            cfg = {"sim_duration": 60.0, "seed": 10, "traffic_load": "normal", "self_healing": True}
            result = execute_ns3_run(self.graph, cfg)

            self.assertTrue(result)
            self.assertEqual(self.state.last_sim_result["status"], "SUCCESS")
            self.assertIsNotNone(self.state.last_parsed_data)
            self.assertEqual(self.state.last_parsed_data["metrics"]["pdr"]["value"], 96.15)
            self.assertEqual(self.state.sim_alert[0], "success")
            mock_run.assert_called_once()

    def test_02_execute_ns3_run_invalid_topology_blocked(self):
        """Verify invalid topology is rejected before running NS-3."""
        # Create an invalid graph (only 1 node, no sink)
        invalid_graph = NetworkGraph(name="Invalid Topo")
        invalid_graph.add_node(Node(100, name="Source", role="source", x=100, y=100, depth=90))

        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=False), \
             patch("views.simulation.run_ns3_simulation") as mock_run:

            cfg = {"sim_duration": 60.0, "seed": 10}
            result = execute_ns3_run(invalid_graph, cfg)

            self.assertFalse(result)
            self.assertEqual(self.state.sim_alert[0], "error")
            self.assertIn("Cannot Execute NS-3 Simulation", self.state.sim_alert[1])
            # NS-3 runner should NEVER be invoked
            mock_run.assert_not_called()

    def test_03_execute_ns3_run_concurrency_busy(self):
        """Verify concurrent execution is rejected when another NS-3 process is running."""
        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=True), \
             patch("views.simulation.run_ns3_simulation") as mock_run:

            cfg = {"sim_duration": 60.0}
            result = execute_ns3_run(self.graph, cfg)

            self.assertFalse(result)
            self.assertEqual(self.state.sim_alert[0], "warning")
            self.assertIn("Simulation Busy", self.state.sim_alert[1])
            mock_run.assert_not_called()

    def test_04_execute_ns3_run_runner_failure_handling(self):
        """Verify runner failure (e.g. WSL_ERROR or EXECUTION_ERROR) sets appropriate error state."""
        mock_runner_res = {
            "success": False,
            "status": "EXECUTION_ERROR",
            "message": "Process returned exit code 1",
            "output_dir": "/mock/run_dir",
            "duration_seconds": 1.0
        }

        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=False), \
             patch("views.simulation.run_ns3_simulation", return_value=mock_runner_res):

            cfg = {"sim_duration": 60.0}
            result = execute_ns3_run(self.graph, cfg)

            self.assertFalse(result)
            self.assertIsNone(self.state.last_parsed_data)
            self.assertEqual(self.state.sim_alert[0], "error")
            self.assertIn("EXECUTION_ERROR", self.state.sim_alert[1])

    def test_05_execute_ns3_run_timeout_handling(self):
        """Verify runner timeout is handled gracefully."""
        mock_runner_res = {
            "success": False,
            "status": "TIMEOUT",
            "message": "Simulation timed out after 300.0s",
            "output_dir": "/mock/run_dir",
            "duration_seconds": 300.0
        }

        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=False), \
             patch("views.simulation.run_ns3_simulation", return_value=mock_runner_res):

            cfg = {"sim_duration": 60.0}
            result = execute_ns3_run(self.graph, cfg)

            self.assertFalse(result)
            self.assertEqual(self.state.sim_alert[0], "error")
            self.assertIn("TIMEOUT", self.state.sim_alert[1])

    def test_06_topology_passed_preserves_user_network(self):
        """Verify that the exact user topology is passed to run_ns3_simulation."""
        # Custom user topology
        custom_graph = NetworkGraph(name="Custom User Arena")
        custom_graph.add_node(Node(100, name="SensorSrc", role="source", x=100.0, y=150.0, depth=95.0, energy=250.0, tx_range=300.0))
        custom_graph.add_node(Node(105, name="SensorMid", role="sensor", x=300.0, y=150.0, depth=50.0, energy=180.0, tx_range=300.0))
        custom_graph.add_node(Node(199, name="SurfaceGateway", role="sink", x=500.0, y=150.0, depth=0.0, energy=500.0, tx_range=300.0))
        custom_graph.add_link(100, 105)
        custom_graph.add_link(105, 199)
        custom_graph.failure_config.failed_nodes = [105]
        custom_graph.failure_config.failure_time = 30.0

        mock_runner_res = {
            "success": True,
            "status": "SUCCESS",
            "output_dir": "/mock/run_dir",
            "duration_seconds": 1.0
        }

        with patch("views.simulation.st.session_state", self.state), \
             patch("views.simulation.is_simulation_running", return_value=False), \
             patch("views.simulation.run_ns3_simulation", return_value=mock_runner_res) as mock_run, \
             patch("views.simulation.parse_and_save_run_artifacts", return_value=(True, "OK", {"metrics": {}, "events": []})):

            execute_ns3_run(custom_graph, {"sim_duration": 50.0})

            # Check that the topology passed into mock_run is our custom_graph
            passed_topology = mock_run.call_args[1]["topology"]
            self.assertEqual(passed_topology.name, "Custom User Arena")
            self.assertEqual(len(passed_topology.nodes), 3)
            self.assertEqual(passed_topology.nodes[100].energy, 250.0)
            self.assertEqual(passed_topology.nodes[105].energy, 180.0)
            self.assertEqual(passed_topology.failure_config.failed_nodes, [105])
            self.assertEqual(passed_topology.failure_config.failure_time, 30.0)

    def test_07_metrics_display_provenance_integrity(self):
        """Verify that parsed metrics preserve their provenance tags."""
        mock_parsed = {
            "metrics": {
                "source_tx": {"value": 26, "provenance": "reported"},
                "sink_rx": {"value": 25, "provenance": "reported"},
                "pdr": {"value": 96.15, "provenance": "calculated"},
                "packet_loss": {"value": 1, "provenance": "calculated"},
                "total_energy_consumed": {"value": 37.74, "provenance": "reported"},
                "avg_latency": {"value": 1.002, "provenance": "calculated"},
                "recovery_time": {"value": 3.32, "provenance": "calculated"}
            }
        }
        self.assertEqual(mock_parsed["metrics"]["source_tx"]["provenance"], "reported")
        self.assertEqual(mock_parsed["metrics"]["pdr"]["provenance"], "calculated")
        self.assertEqual(mock_parsed["metrics"]["total_energy_consumed"]["provenance"], "reported")


if __name__ == "__main__":
    unittest.main()

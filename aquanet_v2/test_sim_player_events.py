"""
test_sim_player_events.py - Unit and Integration Tests for Real Event-Driven Playback.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Step 6 Playback Verification
"""

import os
import json
import unittest

from models.uwsn_graph import get_template_topology
from components.sim_player import render_sim_player_html


class TestSimPlayerEvents(unittest.TestCase):
    """
    Validates that render_sim_player_html properly ingests real NS-3 event traces,
    maintains node ID fidelity, handles empty/corrupted events, and generates interactive controls.
    """

    def setUp(self):
        self.graph = get_template_topology("6-Node Verified Self-Healing")
        self.graph_dict = self.graph.to_dict()
        self.routing_info = self.graph.compute_simulation_routing()

    def test_01_empty_trace_handling(self):
        """Verify that empty event traces produce valid HTML without crashing."""
        html = render_sim_player_html(
            self.graph_dict,
            self.routing_info,
            events=[],
            sim_duration=60.0
        )
        self.assertIsInstance(html, str)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("No NS-3 simulation events loaded", html)
        self.assertIn('id="simSvg"', html)
        self.assertIn('id="timeScrubber"', html)

    def test_02_actual_event_trace_loading(self):
        """Verify that real parsed events from trace_events.json are embedded properly."""
        smoke_trace_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "results_p10_recovery", "dashboard_runs", "run_20261124_010440_smoke_test", "trace_events.json"
        )
        if os.path.exists(smoke_trace_path):
            with open(smoke_trace_path, "r", encoding="utf-8") as f:
                trace_data = json.load(f)
            events = trace_data.get("events", [])
            self.assertGreater(len(events), 0)

            html = render_sim_player_html(
                self.graph_dict,
                self.routing_info,
                events=events,
                sim_duration=60.0
            )
            self.assertIn("CANDIDATE_SELECT", html)
            self.assertIn("SINK_RX", html)
            self.assertIn("SOURCE_TX", html)
            self.assertIn("drawerTitle.textContent", html)
            self.assertIn(f'"time": {events[0]["time"]}', html)

    def test_03_chronological_ordering(self):
        """Verify that events provided out-of-order are sorted chronologically in JS."""
        scrambled_events = [
            {"event_type": "SINK_RX", "time": 25.4, "packet_uid": 10},
            {"event_type": "SOURCE_TX", "time": 2.0, "packet_uid": 1},
            {"event_type": "CANDIDATE_SELECT", "time": 2.15, "node_id": 100, "next_hop": 101, "packet_uid": 1}
        ]
        html = render_sim_player_html(
            self.graph_dict,
            self.routing_info,
            events=scrambled_events,
            sim_duration=30.0
        )
        # Check that sorting logic exists in script
        self.assertIn(".slice().sort((a, b) => a.time - b.time)", html)

    def test_04_playback_controls_present(self):
        """Verify presence of Play, Pause, Reset, Step Back, Step Next, Scrubber."""
        html = render_sim_player_html(self.graph_dict, self.routing_info, events=[])
        self.assertIn('id="btnPlayPause"', html)
        self.assertIn('id="btnRestart"', html)
        self.assertIn('id="btnStepBack"', html)
        self.assertIn('id="btnStepNext"', html)
        self.assertIn('id="timeScrubber"', html)
        self.assertIn('id="scrubberTime"', html)

    def test_05_playback_speeds(self):
        """Verify supported playback speeds: 0.5x, 1x, 2x, 5x."""
        html = render_sim_player_html(self.graph_dict, self.routing_info, events=[])
        self.assertIn('data-speed="0.5"', html)
        self.assertIn('data-speed="1.0"', html)
        self.assertIn('data-speed="2.0"', html)
        self.assertIn('data-speed="5.0"', html)

    def test_06_failure_visualization(self):
        """Verify that FAULT_INJECT event is properly embedded for visual failure handling."""
        fault_event = [{
            "event_type": "FAULT_INJECT",
            "time": 25.0,
            "node_id": 101,
            "details": "Node 101 hardware transceiver failure injected"
        }]
        html = render_sim_player_html(
            self.graph_dict,
            self.routing_info,
            events=fault_event,
            sim_duration=60.0
        )
        self.assertIn("FAULT_INJECT", html)
        self.assertIn("101", html)
        self.assertIn("activeFaultNodes", html)

    def test_07_reroute_visualization(self):
        """Verify that SELF_HEAL_REROUTE event is embedded and targets correct nodes."""
        reroute_event = [{
            "event_type": "SELF_HEAL_REROUTE",
            "time": 27.5,
            "packet_uid": 53,
            "node_id": 100,
            "failed_neighbor": 101,
            "next_hop": 102,
            "score": 0.910783,
            "details": "Node 100 rerouted Packet #53 around failed Node 101 -> Node 102"
        }]
        html = render_sim_player_html(
            self.graph_dict,
            self.routing_info,
            events=reroute_event,
            sim_duration=60.0
        )
        self.assertIn("SELF_HEAL_REROUTE", html)
        self.assertIn("recovery-path", html)
        self.assertIn("activeReroutes", html)

    def test_08_node_id_mapping_integrity(self):
        """Verify that graph nodes map accurately without off-by-one index corruption."""
        html = render_sim_player_html(self.graph_dict, self.routing_info, events=[])
        # Verifies that nodeMap uses n.id
        self.assertIn("nodeMap.set(n.id, n)", html)
        self.assertIn("nodeMap.get(ev.node_id)", html)
        self.assertIn("nodeMap.get(ev.next_hop)", html)

    def test_09_missing_and_partial_events_handled(self):
        """Verify graceful handling when events lack optional fields or have null values."""
        partial_events = [
            {"event_type": "UNKNOWN_CUSTOM", "time": 1.0},
            {"event_type": "SOURCE_TX", "time": 2.0, "node_id": None, "packet_uid": None},
            {"event_type": "CANDIDATE_SELECT", "time": 3.0, "node_id": 9999, "next_hop": 8888},
            {"event_type": "SINK_RX", "time": 4.0, "node_id": None}
        ]
        html = render_sim_player_html(
            self.graph_dict,
            self.routing_info,
            events=partial_events,
            sim_duration=10.0
        )
        self.assertIsInstance(html, str)
        self.assertIn("sourceNode", html)
        self.assertIn("sinkNode", html)

    def test_10_keyboard_shortcuts_and_accessibility(self):
        """Verify accessibility, region labels, and keyboard controls (Space, r, arrows)."""
        html = render_sim_player_html(self.graph_dict, self.routing_info, events=[])
        self.assertIn('role="region"', html)
        self.assertIn('aria-label="Authentic Acoustic Simulation Canvas"', html)
        self.assertIn("ArrowLeft", html)
        self.assertIn("ArrowRight", html)
        self.assertIn("btnRestart.click()", html)


if __name__ == "__main__":
    unittest.main()

"""
Unit and Integration Tests for Step 8.1.1: Fix Connection of Newly Added Sensors.

Verifies:
1. Newly added sensor -> Existing sensor connection.
2. Existing sensor -> Newly added sensor connection.
3. Newly added sensor -> Newly added sensor connection.
4. Newly added sensor -> Sink connection.
5. Newly added sensor -> Source connection.
6. Self-connection rejection (u == v).
7. Duplicate link rejection / idempotent behaviour.
8. Canvas JS Connect tool syntax and event listener safeguards.
9. Topology validation succeeds on newly connected path.
10. NS-3 topology exporter includes newly connected sensors and links.
"""

import unittest
import os
import sys
import json

# Ensure aquanet_v2 is first in sys.path (avoid shadowing by ns-3.41/utils)
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from models.uwsn_graph import NetworkGraph, Node, Link, get_template_topology
from components.network_canvas import render_network_canvas_html
from utils.ns3_topology_export import export_graph_to_ns3_json
from views.build_network import apply_canvas_event_to_graph


class TestConnectTool(unittest.TestCase):
    def setUp(self):
        # Start with standard 6-node template
        self.graph = get_template_topology("6-Node Verified Self-Healing")

    def test_case_1_new_sensor_to_existing_sensor(self):
        """Case 1: Newly added sensor -> Existing sensor."""
        new_id = 201
        new_node = Node(
            node_id=new_id,
            name=f"Relay {new_id}",
            role="sensor",
            x=320.0,
            y=260.0,
            depth=45.0,
            tx_range=250.0
        )
        self.graph.add_node(new_node)
        self.assertIn(new_id, self.graph.nodes)

        # Connect newly added node 201 to existing relay node 101
        link = self.graph.add_link(new_id, 101)
        self.assertIsNotNone(link)
        self.assertEqual(link.source_id, min(new_id, 101))
        self.assertEqual(link.target_id, max(new_id, 101))
        self.assertIn("101-201", self.graph.links)
        self.assertIn(101, self.graph.get_neighbors(new_id))
        self.assertIn(new_id, self.graph.get_neighbors(101))

    def test_case_2_existing_sensor_to_new_sensor(self):
        """Case 2: Existing sensor -> Newly added sensor."""
        new_id = 202
        new_node = Node(
            node_id=new_id,
            name=f"Relay {new_id}",
            role="sensor",
            x=450.0,
            y=200.0,
            depth=40.0,
            tx_range=250.0
        )
        self.graph.add_node(new_node)

        # Connect existing relay 102 to newly added node 202
        link = self.graph.add_link(102, new_id)
        self.assertIsNotNone(link)
        self.assertEqual(link.source_id, min(102, new_id))
        self.assertEqual(link.target_id, max(102, new_id))
        self.assertIn("102-202", self.graph.links)
        self.assertIn(202, self.graph.get_neighbors(102))

    def test_case_3_new_sensor_to_new_sensor(self):
        """Case 3: Newly added sensor -> Newly added sensor."""
        node_a = Node(node_id=203, name="Relay A", role="sensor", x=300.0, y=300.0, depth=50.0, tx_range=250.0)
        node_b = Node(node_id=204, name="Relay B", role="sensor", x=400.0, y=300.0, depth=50.0, tx_range=250.0)
        self.graph.add_node(node_a)
        self.graph.add_node(node_b)

        link = self.graph.add_link(203, 204)
        self.assertIsNotNone(link)
        self.assertIn("203-204", self.graph.links)
        self.assertIn(204, self.graph.get_neighbors(203))
        self.assertIn(203, self.graph.get_neighbors(204))

    def test_case_4_new_sensor_to_sink(self):
        """Case 4: Newly added sensor -> Sink."""
        new_id = 205
        # Sink is node 199 at (760, 80)
        new_node = Node(
            node_id=new_id,
            name=f"Gateway Relay {new_id}",
            role="sensor",
            x=680.0,
            y=120.0,
            depth=15.0,
            tx_range=250.0
        )
        self.graph.add_node(new_node)

        sink_id = 199
        self.assertIn(sink_id, self.graph.nodes)
        self.assertEqual(self.graph.nodes[sink_id].role, "sink")

        link = self.graph.add_link(new_id, sink_id)
        self.assertIsNotNone(link)
        self.assertIn(f"{min(new_id, sink_id)}-{max(new_id, sink_id)}", self.graph.links)
        self.assertIn(sink_id, self.graph.get_neighbors(new_id))

    def test_case_5_new_sensor_to_source(self):
        """Case 5: Newly added sensor -> Source."""
        new_id = 206
        # Source is node 100 at (90, 420)
        new_node = Node(
            node_id=new_id,
            name=f"Seafloor Relay {new_id}",
            role="sensor",
            x=180.0,
            y=380.0,
            depth=80.0,
            tx_range=250.0
        )
        self.graph.add_node(new_node)

        source_id = 100
        self.assertIn(source_id, self.graph.nodes)
        self.assertEqual(self.graph.nodes[source_id].role, "source")

        link = self.graph.add_link(new_id, source_id)
        self.assertIsNotNone(link)
        self.assertIn(f"{min(new_id, source_id)}-{max(new_id, source_id)}", self.graph.links)
        self.assertIn(source_id, self.graph.get_neighbors(new_id))

    def test_case_6_self_connection_rejected(self):
        """Test rejection of self-connection (u == v)."""
        link = self.graph.add_link(100, 100)
        self.assertIsNone(link)

        # Also for newly added node
        new_id = 207
        self.graph.add_node(Node(node_id=new_id, name="Test", role="sensor"))
        link_new = self.graph.add_link(new_id, new_id)
        self.assertIsNone(link_new)

    def test_case_7_duplicate_link_handling(self):
        """Test duplicate link handling: existing link returns updated Link object without corrupting graph."""
        link1 = self.graph.add_link(100, 101)
        self.assertIsNotNone(link1)
        initial_link_count = len(self.graph.links)

        # Add same link again
        link2 = self.graph.add_link(100, 101)
        self.assertIsNotNone(link2)
        self.assertEqual(len(self.graph.links), initial_link_count)
        self.assertEqual(link1.id, link2.id)

    def test_case_8_canvas_html_and_js_event_safeguards(self):
        """Verify canvas HTML generation includes click stopPropagation and background guard."""
        html = render_network_canvas_html(self.graph.to_dict())
        self.assertIn("handleConnectClick(node.id)", html)
        self.assertIn("g.addEventListener(\"click\"", html)
        self.assertIn("e.stopPropagation()", html)
        self.assertIn("parseInt(nodeId, 10)", html)
        self.assertIn("e.target !== svg && e.target.id !== \"svgCanvas\"", html)

    def test_case_9_topology_validation_with_new_path(self):
        """Verify topology validation succeeds when a new relay path is formed."""
        # Add intermediate relay and connect Source 100 -> 210 -> Sink 199
        new_relay = Node(
            node_id=210,
            name="Super Relay 210",
            role="sensor",
            x=400.0,
            y=250.0,
            depth=50.0,
            tx_range=500.0
        )
        self.graph.add_node(new_relay)
        self.graph.add_link(100, 210)
        self.graph.add_link(210, 199)

        is_valid, issues = self.graph.validate_topology()
        self.assertTrue(is_valid)
        self.assertEqual(len(issues), 0)

        routing = self.graph.compute_simulation_routing()
        self.assertTrue(len(routing["primary_path"]) >= 2)
        self.assertEqual(routing["primary_path"][0], 100)
        self.assertEqual(routing["primary_path"][-1], 199)

    def test_case_10_ns3_topology_exporter_includes_new_nodes_and_links(self):
        """Verify export_graph_to_ns3_json includes newly connected nodes and links."""
        new_relay = Node(
            node_id=220,
            name="Export Relay 220",
            role="sensor",
            x=350.0,
            y=250.0,
            depth=50.0,
            tx_range=300.0
        )
        self.graph.add_node(new_relay)
        self.graph.add_link(101, 220)

        out_path = os.path.join(os.path.dirname(__file__), "test_export_tmp.json")
        try:
            success, msg, abs_path, warnings = export_graph_to_ns3_json(self.graph, out_path)
            self.assertTrue(success, f"Export failed: {msg}")
            self.assertTrue(os.path.exists(abs_path))

            with open(abs_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            node_ids = [n["id"] for n in data["nodes"]]
            self.assertIn(220, node_ids)

            # Check links (schema: links is a list of {"u": int, "v": int})
            links = data["links"]
            has_new_link = any(
                (l["u"] == min(101, 220) and l["v"] == max(101, 220))
                for l in links
            )
            self.assertTrue(has_new_link, "Link 101-220 not found in exported NS-3 JSON")
        finally:
            if os.path.exists(out_path):
                os.remove(out_path)

    def test_case_11_empty_canvas_starts_truly_empty(self):
        """Empty Canvas template starts with 0 nodes and 0 links without crashing render."""
        empty_g = get_template_topology("Empty Canvas")
        self.assertEqual(len(empty_g.nodes), 0)
        self.assertEqual(len(empty_g.links), 0)
        html = render_network_canvas_html(empty_g.to_dict())
        self.assertIn("Empty Canvas", html)
        self.assertIn("mouseDownOnBackground", html)
        self.assertIn("connect-source", html)
        self.assertIn("duplicate prevented", html)

    def test_case_12_empty_canvas_add_two_sensors_and_connect_via_canvas_events(self):
        """Reproduce: start empty, add two sensors via canvas, connect them, verify NetworkGraph sync & duplicate prevention."""
        empty_g = get_template_topology("Empty Canvas")
        state = {}

        # Add Sensor 1 from canvas
        ev1 = {
            "event_id": "e1",
            "action": "add_node",
            "payload": {"node": {"id": 1, "name": "Sensor 1", "role": "sensor", "x": 170, "y": 175, "depth": 29, "energy": 100.0, "tx_range": 250.0, "status": "Operational"}}
        }
        self.assertTrue(apply_canvas_event_to_graph(empty_g, ev1, state))
        self.assertIn(1, empty_g.nodes)
        self.assertEqual(len(empty_g.links), 0)

        # Add Sensor 2 from canvas (staggered, no auto-link)
        ev2 = {
            "event_id": "e2",
            "action": "add_node",
            "payload": {"node": {"id": 2, "name": "Sensor 2", "role": "sensor", "x": 340, "y": 175, "depth": 29, "energy": 100.0, "tx_range": 250.0, "status": "Operational"}}
        }
        self.assertTrue(apply_canvas_event_to_graph(empty_g, ev2, state))
        self.assertIn(2, empty_g.nodes)
        self.assertEqual(len(empty_g.links), 0)
        self.assertNotEqual((empty_g.nodes[1].x, empty_g.nodes[1].y), (empty_g.nodes[2].x, empty_g.nodes[2].y))

        # Connect Sensor 1 -> Sensor 2 via Connect tool event
        ev_conn = {
            "event_id": "e3",
            "action": "connect_link",
            "payload": {"source_id": 1, "target_id": 2, "link_id": "1-2"}
        }
        self.assertTrue(apply_canvas_event_to_graph(empty_g, ev_conn, state))
        self.assertTrue(empty_g.has_link(1, 2))
        self.assertEqual(len(empty_g.links), 1)
        self.assertEqual(empty_g.links["1-2"].source_id, 1)
        self.assertEqual(empty_g.links["1-2"].target_id, 2)

        # Replaying same event_id is ignored cleanly
        self.assertFalse(apply_canvas_event_to_graph(empty_g, ev_conn, state))

        # Attempting duplicate connection (either direction) is prevented cleanly
        ev_dup = {
            "event_id": "e4",
            "action": "connect_link",
            "payload": {"source_id": 2, "target_id": 1, "link_id": "1-2"}
        }
        self.assertFalse(apply_canvas_event_to_graph(empty_g, ev_dup, state))
        self.assertEqual(len(empty_g.links), 1)

        # Rendered canvas HTML immediately reflects the connected link
        updated_html = render_network_canvas_html(empty_g.to_dict())
        self.assertIn('"id": "1-2"', updated_html)

    def test_case_13_connect_new_sensor_to_previously_existing_sensor_via_canvas(self):
        """Verify connecting newly added sensor on empty/seeded graph to previously existing sensor."""
        empty_g = get_template_topology("Empty Canvas")
        empty_g.add_node(Node(10, name="Existing Sensor 10", role="sensor", x=200.0, y=300.0, depth=50.0), auto_link=False)
        state = {}

        # Add new sensor 11 via canvas event
        ev_add = {
            "event_id": "ex1",
            "action": "add_node",
            "payload": {"node": {"id": 11, "name": "Sensor 11", "role": "sensor", "x": 360.0, "y": 300.0, "depth": 50.0}}
        }
        self.assertTrue(apply_canvas_event_to_graph(empty_g, ev_add, state))

        # Connect 11 -> 10
        ev_conn = {
            "event_id": "ex2",
            "action": "connect_link",
            "payload": {"source_id": 11, "target_id": 10, "link_id": "10-11"}
        }
        self.assertTrue(apply_canvas_event_to_graph(empty_g, ev_conn, state))
        self.assertTrue(empty_g.has_link(10, 11))
        self.assertEqual(len(empty_g.links), 1)

    def test_case_14_streamlit_apptest_empty_canvas_add_two_sensors_and_connect(self):
        """End-to-end Streamlit AppTest: Load Empty Canvas, add 2 sensors, verify non-overlap and connect via Link Editor."""
        from streamlit.testing.v1 import AppTest
        app_path = os.path.join(_APP_DIR, "app.py")
        at = AppTest.from_file(app_path, default_timeout=15)
        at.run()
        self.assertFalse(at.exception, f"App raised exception on load: {at.exception}")

        # Navigate to Build Network
        at.session_state["pending_nav"] = "Build Network"
        at.run()
        self.assertFalse(at.exception)

        # Select Empty Canvas and click Load Template
        at.selectbox(key="template_select").set_value("Empty Canvas").run()
        at.button(key="btn_load_template").click().run()
        self.assertFalse(at.exception)
        g = at.session_state["network_graph"]
        self.assertEqual(len(g.nodes), 0)
        self.assertEqual(len(g.links), 0)

        # Click + Sensor twice
        at.button(key="btn_add_sensor_top").click().run()
        at.button(key="btn_add_sensor_top").click().run()
        self.assertFalse(at.exception)
        g = at.session_state["network_graph"]
        self.assertEqual(len(g.nodes), 2)
        self.assertEqual(len(g.links), 0)

        # Verify the two sensors do not overlap on the canvas
        nids = sorted(g.nodes.keys())
        self.assertNotEqual((g.nodes[nids[0]].x, g.nodes[nids[0]].y), (g.nodes[nids[1]].x, g.nodes[nids[1]].y))

        # Verify Endpoint A != Endpoint B in Link Editor and connect them
        sel_u = at.selectbox(key="link_add_u").value
        sel_v = at.selectbox(key="link_add_v").value
        self.assertNotEqual(sel_u, sel_v, "Endpoint A and B defaulted to the same sensor!")
        # Submit Create Link form
        created_clicked = False
        for b in at.button:
            if "Create Link" in str(b.label):
                b.click().run()
                created_clicked = True
                break
        self.assertTrue(created_clicked)
        self.assertFalse(at.exception)
        g = at.session_state["network_graph"]
        self.assertEqual(len(g.links), 1)
        self.assertTrue(g.has_link(nids[0], nids[1]))


if __name__ == "__main__":
    unittest.main()

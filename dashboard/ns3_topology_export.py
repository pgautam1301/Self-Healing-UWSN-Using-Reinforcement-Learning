"""
ns3_topology_export.py - Bridge exporter converting AquaNet NetworkTopology into NS-3 simulation input.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet to NS-3 Custom Topology Bridge
"""

import os
import json
import re
from typing import Dict, Any, Tuple, Optional
from network_models import NetworkTopology, Node


def extract_failure_time(node: Node) -> float:
    """
    Extracts scheduled failure time in seconds for a node.
    Returns:
        float > 0 if a scheduled failure is configured, else -1.0.
    """
    # 1. Check explicit attribute if set
    if hasattr(node, "failure_time") and node.failure_time is not None:
        try:
            val = float(node.failure_time)
            if val > 0.0:
                return val
        except (ValueError, TypeError):
            pass

    # 2. Check status text (e.g. 'Scheduled Failure at 50.0s', 'Fails at 20s')
    combined_text = f"{node.status} {node.notes}"
    match = re.search(r"(?:scheduled\s*failure\s*at|fails?\s*at|failed\s*at|failure\s*at)\s*([0-9\.]+)\s*s?", combined_text, re.IGNORECASE)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            pass

    # 3. If node is marked as failed/sensor_failed without specific time, default to 20.0s
    if node.type == "sensor_failed" or node.status.lower() in ["failed", "sensor_failed"]:
        return 20.0

    return -1.0


def export_topology_for_ns3(topology: NetworkTopology, filepath: str) -> Tuple[bool, str, Optional[str]]:
    """
    Exports the active AquaNet NetworkTopology to an NS-3 compatible JSON file.
    
    The resulting JSON contains:
      - format_version: "1.0"
      - topology_name: str
      - source_id: int
      - sink_id: int
      - target_pos: [x, y, z]
      - nodes: list of nodes ordered with Source at index 0, Sink at index N-1, and intermediate relays
      - links: list of acoustic links
    
    Returns:
        (success, message, filepath)
    """
    is_valid, issues = topology.validate()
    if not is_valid:
        return False, f"Validation Failed: {'; '.join(issues)}", None

    src_node = topology.get_source_node()
    sink_node = topology.get_sink_node()
    if not src_node:
        return False, "Export Failed: No source node designated.", None
    if not sink_node:
        return False, "Export Failed: No sink node designated.", None

    # Sort nodes: Source at index 0, Sink at index N-1, intermediate relays in between
    intermediate_nodes = [
        n for n in topology.nodes.values()
        if n.id != src_node.id and n.id != sink_node.id
    ]
    intermediate_nodes.sort(key=lambda n: n.id)
    ordered_nodes = [src_node] + intermediate_nodes + [sink_node]

    nodes_json = []
    scheduled_failures = []

    for idx, n in enumerate(ordered_nodes):
        fail_time = extract_failure_time(n)
        is_source = (n.id == src_node.id)
        is_sink = (n.id == sink_node.id)
        is_failed = (fail_time > 0.0)

        if is_failed:
            scheduled_failures.append({
                "node_id": n.id,
                "container_index": idx,
                "failure_time": fail_time
            })

        nodes_json.append({
            "id": int(n.id),
            "name": str(n.name),
            "role": str(n.type),
            "container_index": idx,
            "x": round(float(n.x), 2),
            "y": round(float(n.y), 2),
            "z": round(float(n.z), 2),
            "initial_energy": round(float(n.initial_energy), 2),
            "tx_range": round(float(n.tx_range), 2),
            "status": str(n.status),
            "is_source": is_source,
            "is_sink": is_sink,
            "is_failed": is_failed,
            "failure_time": fail_time,
            "notes": str(n.notes)
        })

    # Sort scheduled failures by failure time
    scheduled_failures.sort(key=lambda x: x["failure_time"])

    links_json = [
        {"u": int(min(u, v)), "v": int(max(u, v))}
        for u, v in sorted(topology.links)
    ]

    export_data = {
        "format_version": "1.0",
        "topology_name": topology.name,
        "description": topology.description,
        "node_count": len(ordered_nodes),
        "link_count": len(links_json),
        "source_id": int(src_node.id),
        "sink_id": int(sink_node.id),
        "target_pos": [round(float(sink_node.x), 2), round(float(sink_node.y), 2), round(float(sink_node.z), 2)],
        "scheduled_failures": scheduled_failures,
        "nodes": nodes_json,
        "links": links_json
    }

    # Ensure parent directory exists
    dir_path = os.path.dirname(os.path.abspath(filepath))
    os.makedirs(dir_path, exist_ok=True)

    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2)
        return True, f"Topology successfully exported for NS-3 ({len(ordered_nodes)} nodes) to '{filepath}'.", os.path.abspath(filepath)
    except Exception as e:
        return False, f"Error writing export file: {str(e)}", None


def validate_ns3_topology_json(filepath: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Validates an exported NS-3 topology JSON file for correctness.
    """
    if not os.path.exists(filepath):
        return False, f"File not found: {filepath}", None

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return False, f"Malformed JSON: {str(e)}", None

    # Check required top-level fields
    required_keys = ["format_version", "source_id", "sink_id", "target_pos", "nodes", "links"]
    for k in required_keys:
        if k not in data:
            return False, f"Missing required top-level key: '{k}'", None

    nodes = data.get("nodes", [])
    if len(nodes) < 2:
        return False, f"Insufficient nodes: found {len(nodes)}, required >= 2", None

    # Check Source (index 0) and Sink (last index)
    if not nodes[0].get("is_source"):
        return False, f"Index 0 node is not designated as Source (id={nodes[0].get('id')})", None
    if not nodes[-1].get("is_sink"):
        return False, f"Last index node is not designated as Sink (id={nodes[-1].get('id')})", None

    # Check unique IDs
    seen_ids = set()
    for n in nodes:
        nid = n.get("id")
        if nid in seen_ids:
            return False, f"Duplicate node ID detected: {nid}", None
        seen_ids.add(nid)
        for field in ["x", "y", "z", "initial_energy", "tx_range"]:
            if field not in n:
                return False, f"Node {nid} missing required field '{field}'", None

    return True, f"Valid NS-3 topology JSON ({len(nodes)} nodes, {len(data.get('links', []))} links).", data

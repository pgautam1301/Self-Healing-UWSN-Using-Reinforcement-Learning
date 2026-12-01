"""
ns3_topology_export.py - Bridge exporter converting AquaNet v2 NetworkGraph into NS-3 custom topology JSON.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet v2 to NS-3 Custom Topology Bridge

Converts AquaNet v2 in-memory NetworkGraph topologies into the exact JSON schema
expected by the NS-3 self-healing simulation executable (self-healing-verify.cc).
"""

import os
import json
from typing import Dict, Any, List, Tuple, Optional, Union

# Import models safely
try:
    from models.uwsn_graph import NetworkGraph, Node, Link, FailureConfig
except ImportError:
    from aquanet_v2.models.uwsn_graph import NetworkGraph, Node, Link, FailureConfig


# ---------------------------------------------------------------------------
# Coordinate Conversion & Physical Scaling
# ---------------------------------------------------------------------------
# AquaNet v2 defines node coordinates in an 800m x 500m acoustic simulation arena:
# - x: Horizontal position in meters (0.0 to 900.0 m)
# - y: Lateral horizontal position in meters (0.0 to 600.0 m)
# - depth: Vertical depth in meters from the water surface (0.0m = surface, 100.0m = seafloor)
#
# NS-3 (self-healing-verify.cc) uses a 3D Cartesian Vector(x, y, z) where:
# - x: Horizontal position in meters
# - y: Lateral horizontal position in meters
# - z: Elevation above seafloor in meters (0.0m = seafloor/source, 100.0m = water surface/sink)
#
# Transformation formula:
#   x_ns3 = x * scale_xy
#   y_ns3 = y * scale_xy
#   z_ns3 = max(0.0, min(max_depth, max_depth - depth))   [Elevation mode, default]
#      OR   depth                                          [Depth mode]
# ---------------------------------------------------------------------------

DEFAULT_MAX_DEPTH_METERS = 100.0
DEFAULT_TX_RANGE_METERS = 250.0


def convert_coordinates(
    x: float,
    y: float,
    depth: float,
    scale_xy: float = 1.0,
    max_depth: float = DEFAULT_MAX_DEPTH_METERS,
    z_mode: str = "elevation"
) -> Tuple[float, float, float]:
    """
    Converts AquaNet v2 coordinates to NS-3 3D Vector(x, y, z) coordinates.

    Parameters:
        x: Horizontal position in meters (from canvas / graph).
        y: Lateral position in meters.
        depth: Depth in meters from sea surface (0m = surface, 100m = seafloor).
        scale_xy: Scaling multiplier for x and y (default 1.0, 1 pixel = 1 meter).
        max_depth: Water column depth in meters (default 100.0m).
        z_mode: "elevation" maps surface=max_depth, seafloor=0 (matching NS-3 VBF default).
                "depth" maps surface=0, seafloor=max_depth.

    Returns:
        (x_ns3, y_ns3, z_ns3) as floats rounded to 2 decimal places.
    """
    x_ns3 = round(float(x) * float(scale_xy), 2)
    y_ns3 = round(float(y) * float(scale_xy), 2)

    if z_mode == "elevation":
        z_ns3 = round(max(0.0, float(max_depth) - float(depth)), 2)
    else:
        z_ns3 = round(max(0.0, float(depth)), 2)

    return (x_ns3, y_ns3, z_ns3)


# ---------------------------------------------------------------------------
# Topology Validation for NS-3
# ---------------------------------------------------------------------------
def validate_graph_for_ns3(
    graph: NetworkGraph,
    active_source_id: Optional[int] = None
) -> Tuple[bool, List[str], List[str]]:
    """
    Validates whether an AquaNet v2 NetworkGraph meets the strict schema and
    operational constraints required by NS-3's self-healing-verify.cc custom topology loader.

    Returns:
        (is_valid, errors, warnings)
        - errors: Fatal issues that prevent export (e.g. missing sink, duplicate IDs).
        - warnings: Non-fatal notices (e.g. unsupported link failure configuration).
    """
    errors: List[str] = []
    warnings: List[str] = []

    if graph is None:
        return False, ["NetworkGraph instance is None."], []

    nodes = graph.nodes
    if len(nodes) < 2:
        errors.append(f"NS-3 requires at least 2 nodes (found {len(nodes)}).")
        return False, errors, warnings

    # 1. Check Source Nodes
    if active_source_id is not None:
        if active_source_id not in nodes:
            errors.append(f"Selected source node {active_source_id} does not exist in topology.")
            sources = []
        else:
            sel_src = nodes[active_source_id]
            if sel_src.role != "source":
                errors.append(f"Selected node {active_source_id} has role '{sel_src.role}', not 'source'.")
                sources = []
            else:
                sources = [sel_src]
    else:
        sources = [n for n in nodes.values() if n.role == "source"]
        if len(sources) == 0:
            errors.append("No Source node found. Exactly 1 node with role='source' is required by NS-3.")
        elif len(sources) > 1:
            src_ids = [n.id for n in sources]
            errors.append(f"Multiple Source nodes found ({src_ids}). NS-3 custom topology loader strictly requires exactly 1 Source.")

    # 2. Check Sink Nodes
    sinks = [n for n in nodes.values() if n.role == "sink"]
    if len(sinks) == 0:
        errors.append("No Sink node found. Exactly 1 node with role='sink' is required by NS-3.")
    elif len(sinks) > 1:
        sink_ids = [n.id for n in sinks]
        errors.append(f"Multiple Sink nodes found ({sink_ids}). NS-3 custom topology loader strictly requires exactly 1 Sink.")

    # 3. Source and Sink identity check
    if len(sources) == 1 and len(sinks) == 1:
        if sources[0].id == sinks[0].id:
            errors.append(f"Source and Sink cannot share the same node ID ({sources[0].id}).")

    # 4. Node ID and Property Validation
    seen_ids = set()
    for nid, node in nodes.items():
        if not isinstance(nid, int) or nid < 0:
            errors.append(f"Node ID '{nid}' must be a non-negative integer.")
        if nid in seen_ids:
            errors.append(f"Duplicate node ID detected: {nid}.")
        seen_ids.add(nid)

        if node.energy <= 0.0:
            errors.append(f"Node {nid} has non-positive initial energy ({node.energy} J). Energy must be > 0.0 J.")
        if node.tx_range <= 0.0:
            errors.append(f"Node {nid} has non-positive transmission range ({node.tx_range} m). Range must be > 0.0 m.")

    # 5. Link Endpoint Validation
    for lid, link in graph.links.items():
        if link.source_id not in nodes:
            errors.append(f"Link '{lid}' references non-existent endpoint node {link.source_id}.")
        if link.target_id not in nodes:
            errors.append(f"Link '{lid}' references non-existent endpoint node {link.target_id}.")
        if link.source_id == link.target_id:
            errors.append(f"Link '{lid}' connects node {link.source_id} to itself.")

    # 6. Failure Configuration Compatibility Check
    fc = getattr(graph, "failure_config", None)
    if fc:
        # Check failed nodes exist
        for fnid in fc.failed_nodes:
            if fnid not in nodes:
                errors.append(f"Scheduled failure references non-existent node ID: {fnid}.")
            elif fnid in [s.id for s in sources]:
                warnings.append(f"Source node {fnid} is scheduled to fail; this will halt packet injection.")
            elif fnid in [s.id for s in sinks]:
                warnings.append(f"Sink node {fnid} is scheduled to fail; this will prevent packet delivery.")

        # Check unsupported link failure configuration
        if hasattr(fc, "failed_links") and len(fc.failed_links) > 0:
            warnings.append(
                f"FailureConfig contains {len(fc.failed_links)} failed links {fc.failed_links}. "
                "The current NS-3 custom topology loader only supports node transceiver failure injection; "
                "link failure schedules will not be executed by the C++ engine."
            )

    return (len(errors) == 0, errors, warnings)


# ---------------------------------------------------------------------------
# Exporter Core Implementation
# ---------------------------------------------------------------------------
def export_graph_to_ns3_dict(
    graph: NetworkGraph,
    scale_xy: float = 1.0,
    max_depth: float = DEFAULT_MAX_DEPTH_METERS,
    z_mode: str = "elevation",
    active_source_id: Optional[int] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]], List[str]]:
    """
    Converts an AquaNet v2 NetworkGraph into the exact dictionary schema
    required by NS-3's self-healing-verify.cc loader.

    Schema:
    {
      "format_version": "1.0",
      "topology_name": str,
      "description": str,
      "node_count": int,
      "link_count": int,
      "source_id": int,
      "sink_id": int,
      "target_pos": [x, y, z],
      "scheduled_failures": [
        {"node_id": int, "container_index": int, "failure_time": float}
      ],
      "nodes": [
        {
          "id": int,
          "name": str,
          "role": str,
          "container_index": int,
          "x": float,
          "y": float,
          "z": float,
          "initial_energy": float,
          "tx_range": float,
          "status": str,
          "is_source": bool,
          "is_sink": bool,
          "is_failed": bool,
          "failure_time": float,
          "notes": str
        }
      ],
      "links": [
        {"u": int, "v": int}
      ]
    }

    Node Ordering Requirement in NS-3:
    - Index 0: Source node (is_source=True)
    - Index 1 to N-2: Intermediate sensor/relay nodes (sorted by node ID)
    - Index N-1: Sink node (is_sink=True)

    Returns:
        (success, message, result_dict, warnings)
    """
    is_valid, errors, warnings = validate_graph_for_ns3(graph, active_source_id=active_source_id)
    if not is_valid:
        return False, f"Validation Failed: {'; '.join(errors)}", None, warnings

    if active_source_id is not None:
        source_node = graph.nodes[int(active_source_id)]
    else:
        source_node = [n for n in graph.nodes.values() if n.role == "source"][0]
    sink_node = [n for n in graph.nodes.values() if n.role == "sink"][0]

    # Deterministic node ordering:
    # 1. Source at container index 0
    # 2. Relays sorted deterministically by node ID
    # 3. Sink at container index N-1
    intermediate_nodes = [
        n for n in graph.nodes.values()
        if n.id != source_node.id and n.id != sink_node.id
    ]
    intermediate_nodes.sort(key=lambda n: n.id)
    ordered_nodes = [source_node] + intermediate_nodes + [sink_node]

    # Map failures from FailureConfig or individual node attributes
    fc = getattr(graph, "failure_config", None)
    failed_nodes_set = set(fc.failed_nodes) if fc else set()
    global_fail_time = float(fc.failure_time) if (fc and hasattr(fc, "failure_time")) else 25.0

    nodes_json = []
    scheduled_failures = []

    for idx, n in enumerate(ordered_nodes):
        is_src = (n.id == source_node.id)
        is_snk = (n.id == sink_node.id)

        # Determine if this node is scheduled to fail
        fail_time = -1.0
        own_time = (float(n.failure_time) if getattr(n, "failure_time", None) is not None
                    and float(n.failure_time) > 0.0 else None)
        if n.id in failed_nodes_set:
            # a sensor can have its own failure time (sensors failing one after another)
            fail_time = own_time if own_time is not None else global_fail_time
        elif own_time is not None:
            fail_time = own_time
        elif n.status == "Failed":
            fail_time = global_fail_time

        is_failed = (fail_time > 0.0)

        # Coordinate conversion
        x_ns3, y_ns3, z_ns3 = convert_coordinates(
            n.x, n.y, n.depth,
            scale_xy=scale_xy,
            max_depth=max_depth,
            z_mode=z_mode
        )

        export_role = "relay" if (not is_src and str(n.role) == "source") else str(n.role)

        node_dict = {
            "id": int(n.id),
            "name": str(n.name) if n.name else f"Node {n.id}",
            "role": export_role,
            "container_index": idx,
            "x": x_ns3,
            "y": y_ns3,
            "z": z_ns3,
            "initial_energy": round(float(n.energy), 2),
            "tx_range": round(float(n.tx_range), 2),
            "status": "Failed" if is_failed else str(n.status),
            "is_source": is_src,
            "is_sink": is_snk,
            "is_failed": is_failed,
            "failure_time": round(fail_time, 2),
            "notes": str(n.notes) if hasattr(n, "notes") else ""
        }
        nodes_json.append(node_dict)

        if is_failed:
            scheduled_failures.append({
                "node_id": int(n.id),
                "container_index": idx,
                "failure_time": round(fail_time, 2)
            })

    # Sort scheduled failures deterministically by failure time, then container index
    scheduled_failures.sort(key=lambda item: (item["failure_time"], item["container_index"]))

    # Deterministic links: sorted by (u, v) with u < v
    links_json = []
    seen_links = set()
    for link in graph.links.values():
        u = min(int(link.source_id), int(link.target_id))
        v = max(int(link.source_id), int(link.target_id))
        if (u, v) not in seen_links:
            seen_links.add((u, v))
            links_json.append({"u": u, "v": v})
    links_json.sort(key=lambda item: (item["u"], item["v"]))

    # Target position is the 3D position of the Sink
    sink_x, sink_y, sink_z = convert_coordinates(
        sink_node.x, sink_node.y, sink_node.depth,
        scale_xy=scale_xy,
        max_depth=max_depth,
        z_mode=z_mode
    )
    target_pos = [sink_x, sink_y, sink_z]

    export_data: Dict[str, Any] = {
        "format_version": "1.0",
        "topology_name": str(graph.name) if graph.name else "AquaNet V2 Topology",
        "description": f"Exported from AquaNet v2 Studio for NS-3.41 Aqua-Sim NG ({len(ordered_nodes)} nodes, {len(links_json)} links)",
        "node_count": len(ordered_nodes),
        "link_count": len(links_json),
        "source_id": int(source_node.id),
        "sink_id": int(sink_node.id),
        "target_pos": target_pos,
        "scheduled_failures": scheduled_failures,
        "nodes": nodes_json,
        "links": links_json
    }

    msg = f"Topology successfully exported ({len(ordered_nodes)} nodes, {len(links_json)} links, {len(scheduled_failures)} scheduled failures)."
    return True, msg, export_data, warnings


def export_graph_to_ns3_json(
    graph: NetworkGraph,
    filepath: str,
    scale_xy: float = 1.0,
    max_depth: float = DEFAULT_MAX_DEPTH_METERS,
    z_mode: str = "elevation",
    active_source_id: Optional[int] = None
) -> Tuple[bool, str, Optional[str], List[str]]:
    """
    Exports the AquaNet v2 NetworkGraph to a valid NS-3 JSON file at filepath.

    Parameters:
        graph: AquaNet v2 NetworkGraph instance.
        filepath: Target output file path.
        scale_xy: Scaling factor for X and Y coordinates.
        max_depth: Depth of water column in meters (default 100m).
        z_mode: "elevation" or "depth".

    Returns:
        (success, message, absolute_filepath, warnings)
    """
    success, msg, data, warnings = export_graph_to_ns3_dict(
        graph,
        scale_xy=scale_xy,
        max_depth=max_depth,
        z_mode=z_mode,
        active_source_id=active_source_id
    )
    if not success or data is None:
        return False, msg, None, warnings

    try:
        abs_path = os.path.abspath(filepath)
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        with open(abs_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True, f"NS-3 topology JSON written to '{abs_path}'.", abs_path, warnings
    except Exception as e:
        return False, f"Error writing JSON file '{filepath}': {str(e)}", None, warnings


def validate_ns3_topology_json_file(filepath: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Validates an exported NS-3 topology JSON file against the parsing logic of
    scratch/self-healing-verify.cc.

    Returns:
        (is_valid, message, parsed_dict)
    """
    if not os.path.isfile(filepath):
        return False, f"File does not exist: {filepath}", None

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return False, f"Invalid JSON syntax in '{filepath}': {str(e)}", None

    required_keys = ["format_version", "source_id", "sink_id", "target_pos", "nodes", "links"]
    for rk in required_keys:
        if rk not in data:
            return False, f"Missing required top-level field '{rk}'.", None

    nodes = data.get("nodes", [])
    if len(nodes) < 2:
        return False, f"NS-3 requires at least 2 nodes (found {len(nodes)}).", None

    # Check Source (must be container index 0)
    if not nodes[0].get("is_source"):
        return False, f"Container index 0 node (ID {nodes[0].get('id')}) must have is_source=True.", None

    # Check Sink (must be container index N-1)
    if not nodes[-1].get("is_sink"):
        return False, f"Container index {len(nodes)-1} node (ID {nodes[-1].get('id')}) must have is_sink=True.", None

    if nodes[0].get("id") == nodes[-1].get("id"):
        return False, f"Source and Sink cannot share the same node ID ({nodes[0].get('id')}).", None

    # Check Node Fields
    seen_ids = set()
    for idx, n in enumerate(nodes):
        nid = n.get("id")
        if nid is None or nid in seen_ids:
            return False, f"Duplicate or missing ID at container index {idx}: {nid}.", None
        seen_ids.add(nid)

        for req_field in ["x", "y", "z", "initial_energy", "tx_range"]:
            if req_field not in n:
                return False, f"Node {nid} missing required field '{req_field}'.", None

    return True, f"Valid NS-3 topology JSON ({len(nodes)} nodes, {len(data.get('links', []))} links).", data

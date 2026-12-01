"""
uwsn_graph.py - Network Data Models & Graph Topology Engine for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks
"""

import math
from typing import Dict, List, Tuple, Optional, Any, Set


class Node:
    """Represents an underwater acoustic sensor, source, or surface sink."""
    def __init__(
        self,
        node_id: int,
        name: str = "",
        role: str = "sensor",  # "source", "sensor", "relay", "sink"
        x: float = 100.0,
        y: float = 100.0,
        depth: float = 50.0,   # Depth in meters from surface (0m = surface sink, 100m = seafloor)
        energy: float = 100.0,
        max_energy: float = 100.0,
        tx_range: float = 250.0,
        status: str = "Operational",  # "Operational", "Failed", "Low Battery"
        failure_time: Optional[float] = None,
        notes: str = ""
    ):
        self.id = int(node_id)
        self.name = name if name else f"Node {node_id}"
        self.role = role.lower()
        self.x = float(x)
        self.y = float(y)
        self.depth = float(depth)
        self.energy = float(energy)
        self.max_energy = float(max_energy)
        self.tx_range = float(tx_range)
        self.status = status
        self.failure_time = failure_time
        self.notes = notes

    def distance_to(self, other: "Node") -> float:
        """3D Euclidean distance in meters."""
        dx = self.x - other.x
        dy = self.y - other.y
        dz = self.depth - other.depth
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "depth": round(self.depth, 1),
            "energy": round(self.energy, 2),
            "max_energy": round(self.max_energy, 2),
            "tx_range": round(self.tx_range, 1),
            "status": self.status,
            "failure_time": self.failure_time,
            "notes": self.notes
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Node":
        return cls(
            node_id=d.get("id", 1),
            name=d.get("name", ""),
            role=d.get("role", "sensor"),
            x=d.get("x", 100.0),
            y=d.get("y", 100.0),
            depth=d.get("depth", 50.0),
            energy=d.get("energy", 100.0),
            max_energy=d.get("max_energy", 100.0),
            tx_range=d.get("tx_range", 250.0),
            status=d.get("status", "Operational"),
            failure_time=d.get("failure_time"),
            notes=d.get("notes", "")
        )


class Link:
    """Represents an acoustic communication link between two nodes."""
    def __init__(
        self,
        source_id: int,
        target_id: int,
        quality: float = 0.95,  # Link quality (0.0 to 1.0)
        status: str = "Active", # "Active", "Disabled", "Weak"
        distance: float = 0.0,
        failure_time: Optional[float] = None
    ):
        u, v = min(source_id, target_id), max(source_id, target_id)
        self.id = f"{u}-{v}"
        self.source_id = u
        self.target_id = v
        self.quality = max(0.0, min(1.0, float(quality)))
        self.status = status
        self.distance = float(distance)
        self.failure_time = failure_time

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "quality": round(self.quality, 2),
            "status": self.status,
            "distance": round(self.distance, 1),
            "failure_time": self.failure_time
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Link":
        return cls(
            source_id=d.get("source_id", 0),
            target_id=d.get("target_id", 0),
            quality=d.get("quality", 0.95),
            status=d.get("status", "Active"),
            distance=d.get("distance", 0.0),
            failure_time=d.get("failure_time")
        )


class FailureConfig:
    """User-configured fault injection schedule."""
    def __init__(self):
        self.failed_nodes: List[int] = []
        self.failed_links: List[str] = []
        self.low_energy_nodes: Dict[int, float] = {}  # node_id -> reduced energy
        self.weak_links: Dict[str, float] = {}         # link_id -> reduced quality
        self.failure_time: float = 15.0                # Seconds into simulation

    def to_dict(self) -> Dict[str, Any]:
        return {
            "failed_nodes": self.failed_nodes,
            "failed_links": self.failed_links,
            "low_energy_nodes": self.low_energy_nodes,
            "weak_links": self.weak_links,
            "failure_time": self.failure_time
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FailureConfig":
        fc = cls()
        fc.failed_nodes = list(d.get("failed_nodes", []))
        fc.failed_links = list(d.get("failed_links", []))
        fc.low_energy_nodes = {int(k): float(v) for k, v in d.get("low_energy_nodes", {}).items()}
        fc.weak_links = {str(k): float(v) for k, v in d.get("weak_links", {}).items()}
        fc.failure_time = float(d.get("failure_time", 15.0))
        return fc


class NetworkGraph:
    """Manages the full underwater network topology, links, and routing."""
    def __init__(self, name: str = "AquaNet Topology"):
        self.name = name
        self.nodes: Dict[int, Node] = {}
        self.links: Dict[str, Link] = {}
        self.failure_config = FailureConfig()

    def add_node(self, node: Node, auto_link: bool = True) -> bool:
        self.nodes[node.id] = node
        # Automatically compute and add links within transmission range when requested
        if auto_link:
            self.recompute_links_for_node(node.id)
        return True

    def remove_node(self, node_id: int) -> bool:
        if node_id in self.nodes:
            del self.nodes[node_id]
            # Remove incident links
            to_del = [lid for lid, link in self.links.items() if link.source_id == node_id or link.target_id == node_id]
            for lid in to_del:
                del self.links[lid]
            # Remove from failures
            if node_id in self.failure_config.failed_nodes:
                self.failure_config.failed_nodes.remove(node_id)
            if node_id in self.failure_config.low_energy_nodes:
                del self.failure_config.low_energy_nodes[node_id]
            return True
        return False

    def has_link(self, u: int, v: int) -> bool:
        u = int(u)
        v = int(v)
        lid = f"{min(u, v)}-{max(u, v)}"
        return lid in self.links

    def add_link(self, u: int, v: int, quality: Optional[float] = None) -> Optional[Link]:
        u = int(u)
        v = int(v)
        if u == v or u not in self.nodes or v not in self.nodes:
            return None
        lid = f"{min(u, v)}-{max(u, v)}"
        if lid in self.links:
            # Prevent duplicate link creation while preserving existing link state
            return self.links[lid]
        n1 = self.nodes[u]
        n2 = self.nodes[v]
        dist = n1.distance_to(n2)
        eff_range = max(n1.tx_range, n2.tx_range)
        if quality is None:
            quality = max(0.4, min(1.0, 1.0 - (dist / eff_range) * 0.45)) if eff_range > 0 else 0.95
        link = Link(source_id=u, target_id=v, quality=quality, status="Active", distance=dist)
        self.links[link.id] = link
        return link

    def remove_link(self, u: int, v: int) -> bool:
        lid = f"{min(u, v)}-{max(u, v)}"
        if lid in self.links:
            del self.links[lid]
            if lid in self.failure_config.failed_links:
                self.failure_config.failed_links.remove(lid)
            return True
        return False

    def recompute_links_for_node(self, node_id: int):
        """Creates physical links between node and any neighbour within its acoustic range."""
        if node_id not in self.nodes:
            return
        n1 = self.nodes[node_id]
        for other_id, n2 in self.nodes.items():
            if other_id == node_id:
                continue
            dist = n1.distance_to(n2)
            eff_range = max(n1.tx_range, n2.tx_range)
            lid = f"{min(node_id, other_id)}-{max(node_id, other_id)}"
            if dist <= eff_range and lid not in self.links:
                quality = max(0.4, min(1.0, 1.0 - (dist / eff_range) * 0.45))
                self.links[lid] = Link(node_id, other_id, quality=quality, distance=dist)

    def sync_links_with_range(self) -> None:
        """
        Make the drawn links match what NS-3 really does: underwater sound reaches every sensor
        within range, so two nodes are neighbours exactly when their distance is within BOTH
        acoustic ranges (data one way, ACK back the other way).
          * in range, no link drawn  -> link added automatically
          * link drawn, out of range -> status "Too far" (kept on the canvas, never used for routing)
          * "Too far" link back in range -> "Active" again
        """
        ids = sorted(self.nodes)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                n1, n2 = self.nodes[a], self.nodes[b]
                dist = n1.distance_to(n2)
                reach = min(n1.tx_range, n2.tx_range)
                lid = f"{a}-{b}"
                link = self.links.get(lid)
                if dist <= reach:
                    if link is None:
                        q = max(0.4, min(1.0, 1.0 - (dist / reach) * 0.45)) if reach > 0 else 0.95
                        self.links[lid] = Link(a, b, quality=q, distance=dist)
                    elif link.status == "Too far":
                        link.status = "Active"
                elif link is not None:
                    link.status = "Too far"
                if lid in self.links:
                    self.links[lid].distance = dist

    def recompute_all_distances(self):
        """Updates distance on all links."""
        for link in self.links.values():
            if link.source_id in self.nodes and link.target_id in self.nodes:
                link.distance = self.nodes[link.source_id].distance_to(self.nodes[link.target_id])

    def get_neighbors(self, node_id: int, active_only: bool = False) -> List[int]:
        neighbors = []
        for link in self.links.values():
            if link.status == "Too far" or (active_only and link.status != "Active"):
                continue
            if link.source_id == node_id:
                neighbors.append(link.target_id)
            elif link.target_id == node_id:
                neighbors.append(link.source_id)
        return sorted(neighbors)

    def get_source_nodes(self) -> List[Node]:
        return [n for n in self.nodes.values() if n.role == "source"]

    def get_valid_source_nodes(self) -> List[Node]:
        """Returns operational source nodes with positive energy."""
        return sorted(
            [
                n for n in self.nodes.values()
                if n.role == "source" and n.status != "Failed" and n.energy > 0.0
            ],
            key=lambda n: n.id
        )

    def get_sink_nodes(self) -> List[Node]:
        return [n for n in self.nodes.values() if n.role == "sink"]

    def find_all_simple_paths(
        self,
        start_id: int,
        target_id: int,
        max_paths: int = 25,
        include_weak_links: bool = True,
        allow_scheduled_failed_nodes: bool = True
    ) -> List[List[int]]:
        """
        Enumerates all loop-free simple paths from start_id to target_id in the current NetworkGraph.
        Sorted deterministically by hop count and cumulative physical distance.
        """
        if start_id not in self.nodes or target_id not in self.nodes:
            return []
        if start_id == target_id:
            return []

        fc_failed = set(getattr(self.failure_config, "failed_nodes", []) or [])
        all_paths: List[Tuple[int, float, List[int]]] = []

        def _is_node_eligible(nid: int) -> bool:
            n = self.nodes.get(nid)
            if not n:
                return False
            if n.energy <= 0.0:
                return False
            if n.status == "Failed":
                if allow_scheduled_failed_nodes and nid in fc_failed:
                    return True
                return False
            return True

        if not _is_node_eligible(start_id) or not _is_node_eligible(target_id):
            return []

        def _dfs(curr: int, path: List[int], visited: Set[int], dist_acc: float):
            if len(all_paths) >= max_paths * 3:
                return
            if curr == target_id:
                all_paths.append((len(path) - 1, dist_acc, list(path)))
                return

            neighbors = self.get_neighbors(curr, active_only=False)
            for nb in neighbors:
                if nb in visited or not _is_node_eligible(nb):
                    continue
                lid = f"{min(curr, nb)}-{max(curr, nb)}"
                link = self.links.get(lid)
                if not link or link.status == "Disabled":
                    continue
                if not include_weak_links and link.status == "Weak":
                    continue
                visited.add(nb)
                path.append(nb)
                _dfs(nb, path, visited, dist_acc + float(link.distance or 0.0))
                path.pop()
                visited.remove(nb)

        _dfs(start_id, [start_id], {start_id}, 0.0)
        all_paths.sort(key=lambda item: (item[0], item[1], item[2]))
        return [item[2] for item in all_paths[:max_paths]]

    def validate_manual_route(
        self,
        route: List[int],
        source_id: Optional[int] = None,
        sink_id: Optional[int] = None
    ) -> Tuple[bool, List[str], List[str]]:
        """
        Strictly validates a manually specified initial route against the current NetworkGraph.
        Checks:
        - At least 2 nodes
        - Every node exists
        - No repeated nodes / loops
        - Starts at selected source and ends at selected sink
        - Every consecutive pair has an existing, non-disabled link
        - Node operational status, energy, and acoustic-range warnings
        Returns (is_valid, errors, warnings).
        """
        errors: List[str] = []
        warnings: List[str] = []

        if not route or not isinstance(route, (list, tuple)) or len(route) < 2:
            return False, ["Manual route must contain at least 2 nodes (Source -> ... -> Sink)."], []

        try:
            route_ids = [int(x) for x in route]
        except (ValueError, TypeError):
            return False, ["Manual route contains non-integer node IDs."], []

        # Resolve expected source & sink
        if source_id is None:
            srcs = self.get_source_nodes()
            if srcs:
                source_id = srcs[0].id
        if sink_id is None:
            snks = self.get_sink_nodes()
            if snks:
                sink_id = snks[0].id

        # Check all nodes exist
        for nid in route_ids:
            if nid not in self.nodes:
                errors.append(f"Node {nid} does not exist in the current network topology.")

        if errors:
            return False, errors, warnings

        # Check repeated nodes / loops
        seen: Set[int] = set()
        for nid in route_ids:
            if nid in seen:
                errors.append(f"Loop detected: Node {nid} appears more than once in the route.")
            seen.add(nid)

        # Check endpoints
        if source_id is not None and route_ids[0] != int(source_id):
            errors.append(f"Route must start at selected Source Node {source_id} (starts at Node {route_ids[0]}).")
        if sink_id is not None and route_ids[-1] != int(sink_id):
            errors.append(f"Route must end at selected Sink Node {sink_id} (ends at Node {route_ids[-1]}).")

        fc_failed_nodes = set(getattr(self.failure_config, "failed_nodes", []) or [])
        fc_failed_links = set(getattr(self.failure_config, "failed_links", []) or [])

        # Check node status & energy along route
        for idx, nid in enumerate(route_ids):
            node = self.nodes[nid]
            if idx != 0 and node.role == "source":
                warnings.append(f"Intermediate/end Node {nid} has role 'source'.")
            if idx != len(route_ids) - 1 and node.role == "sink":
                errors.append(f"Sink Node {nid} cannot appear as an intermediate relay hop.")

            if node.energy <= 0.0:
                errors.append(f"Node {nid} has zero residual energy ({node.energy:.1f} J) and cannot forward.")
            elif node.energy <= 20.0 or node.status == "Low Battery":
                warnings.append(f"Low initial energy on Node {nid} ({node.energy:.1f} J) may exhaust quickly.")

            if node.status == "Failed":
                if nid in fc_failed_nodes:
                    t_fail = float(getattr(self.failure_config, "failure_time", 15.0))
                    warnings.append(
                        f"Node {nid} is scheduled to fail at t = {t_fail:.1f}s; initial route will fail over to self-healing."
                    )
                else:
                    errors.append(f"Node {nid} is marked Failed (inactive) and cannot carry initial traffic.")

        # Check consecutive links & acoustic range
        for i in range(len(route_ids) - 1):
            u = route_ids[i]
            v = route_ids[i + 1]
            lid = f"{min(u, v)}-{max(u, v)}"
            link = self.links.get(lid)
            if link is None:
                errors.append(f"No link exists between Node {u} and Node {v} ({lid}).")
                continue
            if link.status == "Disabled":
                errors.append(f"Link {lid} (Node {u} <-> Node {v}) is Disabled.")
                continue
            if lid in fc_failed_links:
                warnings.append(f"Link {lid} is in the fault schedule and may drop packets.")
            if link.status == "Weak" or link.quality < 0.6:
                warnings.append(f"Link {lid} has weak quality ({link.quality:.2f}).")

            n1 = self.nodes[u]
            n2 = self.nodes[v]
            dist = n1.distance_to(n2)
            eff_range = min(n1.tx_range, n2.tx_range)
            max_range = max(n1.tx_range, n2.tx_range)
            if dist > max_range:
                warnings.append(
                    f"Hop Node {u} -> Node {v} physical distance ({dist:.1f}m) exceeds both nodes' tx_range ({max_range:.1f}m); NS-3 RangePropagation will drop packets."
                )
            elif dist > eff_range:
                warnings.append(
                    f"Hop Node {u} -> Node {v} distance ({dist:.1f}m) exceeds min(tx_range)={eff_range:.1f}m (asymmetric range)."
                )

        return (len(errors) == 0, errors, warnings)

    def validate_topology(self) -> Tuple[bool, List[str]]:
        """Validates if network is runnable (has source, sink, and connected path)."""
        self.sync_links_with_range()
        issues = []
        sources = self.get_source_nodes()
        sinks = self.get_sink_nodes()

        if len(sources) == 0:
            issues.append("Missing Source node (add or designate at least one Source node).")
        if len(sinks) == 0:
            issues.append("Missing Sink node (add or designate at least one Sink / Base Station node).")
        if len(self.nodes) < 2:
            issues.append("Network must have at least 2 nodes to communicate.")

        if sources and sinks:
            src = sources[0].id
            snk = sinks[0].id
            primary_path = self.find_path(src, snk, excluded_nodes=set(), excluded_links=set())
            if not primary_path:
                issues.append(f"No communication path exists between Source {src} and Sink {snk}.")

        return (len(issues) == 0, issues)

    def find_path(
        self,
        start_id: int,
        target_id: int,
        excluded_nodes: Set[int] = None,
        excluded_links: Set[str] = None
    ) -> Optional[List[int]]:
        """Dijkstra shortest path based on acoustic distance and link quality."""
        if excluded_nodes is None:
            excluded_nodes = set()
        if excluded_links is None:
            excluded_links = set()

        if start_id not in self.nodes or target_id not in self.nodes:
            return None
        if start_id in excluded_nodes or target_id in excluded_nodes:
            return None

        distances = {nid: float("inf") for nid in self.nodes}
        previous = {nid: None for nid in self.nodes}
        distances[start_id] = 0.0
        unvisited = set(self.nodes.keys()) - excluded_nodes

        while unvisited:
            current = min(unvisited, key=lambda n: distances[n])
            if distances[current] == float("inf"):
                break
            if current == target_id:
                # Reconstruct path
                path = []
                curr = target_id
                while curr is not None:
                    path.append(curr)
                    curr = previous[curr]
                return path[::-1]

            unvisited.remove(current)

            for neighbor in self.get_neighbors(current):
                if neighbor in excluded_nodes or neighbor not in unvisited:
                    continue
                lid = f"{min(current, neighbor)}-{max(current, neighbor)}"
                if lid in excluded_links:
                    continue
                link = self.links.get(lid)
                if link and link.status in ("Disabled", "Too far"):
                    continue

                cost = link.distance / max(0.1, link.quality) if link else 100.0
                new_dist = distances[current] + cost
                if new_dist < distances[neighbor]:
                    distances[neighbor] = new_dist
                    previous[neighbor] = current

        return None

    def compute_simulation_routing(self) -> Dict[str, Any]:
        """
        Computes both the primary routing path and the self-healing alternate route
        given the current failure configuration.
        """
        self.sync_links_with_range()
        sources = self.get_source_nodes()
        sinks = self.get_sink_nodes()
        if not sources or not sinks:
            return {"primary_path": [], "recovery_path": [], "has_recovery": False}

        src_id = sources[0].id
        snk_id = sinks[0].id

        # 1. Primary path under normal operational conditions
        primary_path = self.find_path(src_id, snk_id, excluded_nodes=set(), excluded_links=set()) or []

        # 2. Recovery path under failure conditions
        failed_nodes_set = set(self.failure_config.failed_nodes)
        failed_links_set = set(self.failure_config.failed_links)

        recovery_path = self.find_path(
            src_id,
            snk_id,
            excluded_nodes=failed_nodes_set,
            excluded_links=failed_links_set
        ) or []

        has_recovery = (len(recovery_path) > 1 and recovery_path != primary_path) or (len(recovery_path) > 1 and len(failed_nodes_set) > 0)

        return {
            "source_id": src_id,
            "sink_id": snk_id,
            "primary_path": primary_path,
            "recovery_path": recovery_path,
            "has_recovery": has_recovery,
            "failed_nodes": list(failed_nodes_set),
            "failed_links": list(failed_links_set)
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "links": [l.to_dict() for l in self.links.values()],
            "failure_config": self.failure_config.to_dict()
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "NetworkGraph":
        g = cls(name=d.get("name", "AquaNet Topology"))
        for nd in d.get("nodes", []):
            node = Node.from_dict(nd)
            g.nodes[node.id] = node
        for ld in d.get("links", []):
            link = Link.from_dict(ld)
            g.links[link.id] = link
        if "failure_config" in d:
            g.failure_config = FailureConfig.from_dict(d["failure_config"])
        return g


# ---------------------------------------------------------------------------
# Predefined Template Topologies
# ---------------------------------------------------------------------------
def get_template_topology(template_name: str) -> NetworkGraph:
    """Returns verified predefined underwater network topologies."""
    g = NetworkGraph(name=template_name)

    if template_name == "6-Node Verified Self-Healing":
        # Matches P10.4.5 demonstration topology
        # Source (100) -> Relay 101 (Primary) -> Relay 103 (Merger) -> Relay 104 -> Sink 199
        # Bypass: Relay 102 (Bypass) bypasses Relay 101 when it fails at t = 25s
        g.add_node(Node(100, name="Source 100", role="source", x=80, y=380, depth=95, energy=100.0, tx_range=260.0))
        g.add_node(Node(101, name="Relay 101 (Primary)", role="relay", x=240, y=260, depth=70, energy=100.0, tx_range=260.0))
        g.add_node(Node(102, name="Relay 102 (Bypass)", role="relay", x=240, y=490, depth=60, energy=100.0, tx_range=260.0))
        g.add_node(Node(103, name="Relay 103 (Merger)", role="relay", x=440, y=360, depth=40, energy=100.0, tx_range=260.0))
        g.add_node(Node(104, name="Relay 104", role="relay", x=600, y=260, depth=25, energy=100.0, tx_range=260.0))
        g.add_node(Node(199, name="Surface Sink 199", role="sink", x=760, y=140, depth=5, energy=100.0, tx_range=260.0))

        # Explicit Links
        g.links.clear()
        g.add_link(100, 101, quality=0.96)
        g.add_link(100, 102, quality=0.92)
        g.add_link(101, 103, quality=0.95)
        g.add_link(102, 103, quality=0.94)
        g.add_link(103, 104, quality=0.97)
        g.add_link(104, 199, quality=0.98)

    elif template_name == "12-Node Pipeline Grid":
        # Historical P6.4 benchmark corridor
        g.add_node(Node(12, name="Seafloor Source", role="source", x=60, y=480, depth=98, energy=100.0))
        for i in range(1, 11):
            x = 60 + i * 65
            y = 480 - i * 35
            depth = 95 - i * 8.5
            role = "relay"
            g.add_node(Node(i, name=f"Sensor {i}", role=role, x=x, y=y, depth=depth, energy=100.0))
        g.add_node(Node(11, name="Surface Gateway", role="sink", x=760, y=110, depth=2, energy=100.0))

        g.links.clear()
        # Connect sequential corridor + cross links
        g.add_link(12, 1)
        for i in range(1, 10):
            g.add_link(i, i + 1)
            if i + 2 <= 10:
                g.add_link(i, i + 2, quality=0.82)
        g.add_link(10, 11)
        g.add_link(9, 11, quality=0.88)

    elif template_name == "Multi-Cluster Detour":
        # Cluster with dual redundant forwarding trunks
        g.add_node(Node(1, name="Source 1", role="source", x=80, y=340, depth=90, energy=100.0))
        # Trunk A (Upper)
        g.add_node(Node(2, name="Cluster Head A", role="relay", x=260, y=200, depth=70, energy=100.0))
        g.add_node(Node(3, name="Forwarder A1", role="relay", x=440, y=180, depth=45, energy=100.0))
        # Trunk B (Lower)
        g.add_node(Node(4, name="Cluster Head B", role="relay", x=260, y=460, depth=75, energy=100.0))
        g.add_node(Node(5, name="Forwarder B1", role="relay", x=440, y=440, depth=50, energy=100.0))
        # Cross links & Sink
        g.add_node(Node(6, name="Aggregator 6", role="relay", x=600, y=300, depth=25, energy=100.0))
        g.add_node(Node(10, name="Surface Buoy", role="sink", x=760, y=160, depth=5, energy=100.0))

        g.links.clear()
        g.add_link(1, 2)
        g.add_link(1, 4)
        g.add_link(2, 3)
        g.add_link(4, 5)
        g.add_link(2, 4, quality=0.85)  # Lateral acoustic link
        g.add_link(3, 5, quality=0.88)  # Cross acoustic link
        g.add_link(3, 6)
        g.add_link(5, 6)
        g.add_link(6, 10)

    elif template_name == "Empty Canvas":
        # Genuinely empty canvas with 0 nodes and 0 links
        pass

    else:
        # Unknown template defaults to empty graph
        pass

    return g


def _generate_once(n_sensors: int, layout: str, tx_range: float, attempt: int, variant: int = 1) -> NetworkGraph:
    """One try at building network number `variant` for these settings (see generate_network)."""
    import math
    import random as _random

    n = max(2, int(n_sensors))
    layout = "random" if str(layout).lower().startswith("rand") else "grid"
    rng_m = float(tx_range)
    variant = max(1, int(variant))
    name = f"{n} sensors · {layout} · {int(round(rng_m))} m" + (f" · #{variant}" if variant > 1 else "")
    g = NetworkGraph(name=name)
    # Everything (sink included) stays inside x 60..760 and y 80..480, so it fits a normal laptop canvas.
    x_left, x_sink, y_top, y_bot = 60.0, 760.0, 80.0, 480.0
    gap = min(140.0, 0.6 * rng_m)                 # sink sits one comfortable hop right of the last sensors
    x_span = x_sink - gap - x_left
    pts = []                                      # (x, y, depth, is_last_column)
    if layout == "grid":
        rows = max(3, round(math.sqrt(n * 400.0 / max(1.0, x_span))))   # keeps the grid close to the area's shape
        cols = math.ceil(n / rows)
        step_x = min(x_span / max(1, cols - 1), 0.7 * rng_m)
        step_y = min(400.0 / max(1, rows - 1), 0.7 * rng_m)
        y0 = 280.0 - step_y * (rows - 1) / 2.0
        d_step = min(72.0 / max(1, cols - 1), 0.3 * rng_m)    # depth change per column stays within reach
        # network #1 is the neat grid; #2, #3, ... shift every sensor a little (a different, repeatable network)
        jit = _random.Random(f"grid-{n}-{int(round(rng_m))}-v{variant}-{attempt}") if variant > 1 else None
        for i in range(n):
            r, c = i % rows, i // rows
            x, y, d = x_left + c * step_x, y0 + r * step_y, 92.0 - c * d_step
            if jit:
                x += (jit.random() - 0.5) * 0.5 * step_x
                y += (jit.random() - 0.5) * 0.5 * step_y
                d += (jit.random() - 0.5) * 0.5 * d_step
            pts.append((min(x_sink - gap, max(x_left, x)), min(y_bot, max(y_top, y)), max(5.0, min(95.0, d)),
                        c == cols - 1))
    else:
        seed = f"{n}-{int(round(rng_m))}-{attempt}" if variant == 1 else f"{n}-{int(round(rng_m))}-v{variant}-{attempt}"
        gen = _random.Random(seed)
        width = min(x_span, 0.55 * rng_m * math.sqrt(n))
        height = min(400.0, 0.4 * rng_m * math.sqrt(n))
        for _ in range(n):
            x = x_left + gen.random() * width
            pts.append((x, 280.0 - height / 2 + gen.random() * height, 92.0 - (x - x_left) / max(1.0, width) * 72.0,
                        False))
    pts.sort(key=lambda p: (p[0], p[1]))
    for i, (x, y, d, _last) in enumerate(pts):
        role = "source" if i == 0 else "sensor"
        nid = i + 1
        g.add_node(Node(nid, name=("Source " if role == "source" else "Sensor ") + str(nid), role=role,
                        x=round(x, 1), y=round(y, 1), depth=round(95.0 if role == "source" else d, 1),
                        energy=100.0, tx_range=rng_m), auto_link=False)
    # sink: one hop to the right of the last sensors, level with them, as near the surface as the range allows
    right = max(p[0] for p in pts)
    last = [p for p in pts if p[3]] or [p for p in pts if p[0] >= right - 1e-6] or pts[-1:]
    sink_y = sum(p[1] for p in last) / len(last)
    sink_depth = max(5.0, min(p[2] for p in last) - 0.4 * rng_m)
    sink_id = 199 if n < 199 else n + 1          # 199 is the usual sink number unless a sensor already has it
    g.add_node(Node(sink_id, name=f"Surface Sink {sink_id}", role="sink", x=round(min(x_sink, right + gap), 1),
                    y=round(sink_y, 1), depth=round(sink_depth, 1), energy=100.0, tx_range=rng_m), auto_link=False)
    g.sync_links_with_range()
    return g


def generate_network(n_sensors: int, layout: str = "grid", tx_range: float = 250.0, variant: int = 1) -> NetworkGraph:
    """One source on the sea floor (left), one sink at the surface (right) and sensors in between.

    `variant` numbers the networks for the same settings: #1 is the neat layout, #2, #3, ... are different
    networks. Each number always gives exactly the same network (fixed seeds), so it can be rebuilt later and is
    then recognised with its trained agent. A try that leaves no path from source to sink is replaced by the
    next fixed seed. Name: "<n> sensors · <layout> · <range> m" (+ " · #<variant>" from #2 on).
    """
    g = None
    for attempt in range(25):
        g = _generate_once(n_sensors, layout, tx_range, attempt, variant)
        src, snk = g.get_source_nodes(), g.get_sink_nodes()
        if src and snk and g.find_path(src[0].id, snk[0].id):
            break
    return g

"""
network_identity.py - Which saved network (and trained agent) is this?

A trained agent (the Q-tables) only makes sense for the network it learned on, because every Q-value
belongs to one link, e.g. "sensor 7 -> sensor 12". Every trained agent therefore stores the layout it
learned on (each node's role, position, depth and range).

Before any page is drawn, the network on the canvas is compared with those saved layouts:
  * same number of nodes, same roles, same range, and every node within TOL_M metres of a saved node
      -> it IS that saved network: it takes that network's name (so its trained agent is used) and its
         sensors are renumbered to the saved numbers, so every learned link lines up again
         (the order in which the sensors were placed does not matter);
  * otherwise -> it is a new network with its own name, starting from Q = 0.
The failure setting and battery levels are not compared: any failure can be tested on a saved network.
"""

import glob
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from models.uwsn_graph import NetworkGraph, Node
from utils.rl_learning import AGENT_DIR, agent_path_for

TOL_M = 5.0                                   # positions within +-5 m count as the same place
DEMO_NAME = "6-Node Verified Self-Healing"    # internal name of the demo network (its agent file uses it)
_RESERVED = {"Empty Canvas", "AquaNet Topology", "12-Node Pipeline Grid"}


def _role(r: str) -> str:
    r = (r or "").lower()
    return r if r in ("source", "sink") else "sensor"     # relay and sensor behave the same


def layout_of(graph: NetworkGraph) -> List[Dict[str, Any]]:
    """What gets saved with a trained agent: every node's number, role, place and range."""
    return [{"id": int(n.id), "role": n.role, "name": n.name, "x": round(float(n.x), 2), "y": round(float(n.y), 2),
             "depth": round(float(n.depth), 2), "range": round(float(n.tx_range), 2), "energy": float(n.energy)}
            for n in sorted(graph.nodes.values(), key=lambda n: n.id)]


def display_name(name: str, node_count: Optional[int] = None) -> str:
    """Friendly name for the screen (internal names stay unchanged so agent files keep working)."""
    if name == DEMO_NAME:
        return "Demo network"
    if name == "Empty Canvas" and node_count:
        return f"My network ({node_count} nodes)"
    return name


def saved_networks() -> List[Dict[str, Any]]:
    """Every trained agent that knows its network's name and layout, newest first."""
    out = []
    for meta_p in glob.glob(os.path.join(AGENT_DIR, "agent_*.json")):
        try:
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue
        name = meta.get("network_name")
        layout = (meta.get("signature") or {}).get("layout")
        if not name or not layout or not os.path.isfile(meta_p.replace(".json", ".txt")):
            continue
        out.append({"name": name, "layout": layout, "episodes": int(meta.get("runs_trained", 0)),
                    "last_updated": meta.get("last_updated") or ""})
    out.sort(key=lambda a: a["last_updated"], reverse=True)
    return out


def match_layout(current: List[Dict[str, Any]], saved: List[Dict[str, Any]]) -> Optional[Dict[int, int]]:
    """{current id: saved id} if every node sits within TOL_M of a saved node of the same role and range."""
    if len(current) != len(saved):
        return None
    used, mapping = set(), {}
    for c in current:
        best, best_d = None, None
        for k, s in enumerate(saved):
            if k in used or _role(s["role"]) != _role(c["role"]) or abs(float(s["range"]) - float(c["range"])) > 1.0:
                continue
            d = ((c["x"] - s["x"]) ** 2 + (c["y"] - s["y"]) ** 2 + (c["depth"] - s["depth"]) ** 2) ** 0.5
            if d <= TOL_M and (best_d is None or d < best_d):
                best, best_d = k, d
        if best is None:
            return None
        used.add(best)
        mapping[int(c["id"])] = int(saved[best]["id"])
    return mapping


def renumber(graph: NetworkGraph, mapping: Dict[int, int]) -> NetworkGraph:
    """Same network with node numbers changed (links and failure settings follow)."""
    def m(i):
        return mapping.get(int(i), int(i))

    d = graph.to_dict()
    for nd in d["nodes"]:
        old = int(nd["id"])
        nd["id"] = m(old)
        nd["name"] = re.sub(rf"\b{old}\b", str(nd["id"]), nd.get("name") or "")
    for ld in d["links"]:
        ld["source_id"], ld["target_id"] = m(ld["source_id"]), m(ld["target_id"])
    fc = d.get("failure_config", {})
    fc["failed_nodes"] = [m(n) for n in fc.get("failed_nodes", [])]
    fc["low_energy_nodes"] = {str(m(k)): v for k, v in (fc.get("low_energy_nodes") or {}).items()}
    fc["failed_links"] = []
    g = NetworkGraph.from_dict(d)
    g.sync_links_with_range()
    return g


def _name_taken(name: str) -> bool:
    return os.path.isfile(agent_path_for(name))


def _new_name(graph: NetworkGraph) -> str:
    n = len(graph.nodes)
    name = graph.name or ""
    generated = " sensors · " in name
    my_net = name.startswith("My network (")
    # keep a free name that still describes the network
    if not _name_taken(name) and name not in _RESERVED and name != DEMO_NAME and (
            generated or (my_net and name.startswith(f"My network ({n} nodes)")) or not my_net):
        return name
    base = re.sub(r"( ·)? #\d+$", "", name) if generated else f"My network ({n} nodes)"
    k = 1
    while True:
        cand = base if k == 1 else f"{base} #{k}"
        if not _name_taken(cand):
            return cand
        k += 1


def resolve(graph: NetworkGraph) -> Tuple[NetworkGraph, Dict[str, Any]]:
    """Returns (graph to use, info). info["status"] is 'matched', 'new' or 'empty'."""
    if not graph.nodes:
        return graph, {"status": "empty"}
    current = layout_of(graph)
    for saved in saved_networks():
        mapping = match_layout(current, saved["layout"])
        if mapping is None:
            continue
        g = graph
        if any(k != v for k, v in mapping.items()):
            g = renumber(graph, mapping)
        g.name = saved["name"]
        return g, {"status": "matched", "name": saved["name"], "episodes": saved["episodes"],
                   "display": display_name(saved["name"], len(saved["layout"])), "renumbered": g is not graph}
    new = _new_name(graph)
    if new != graph.name:
        graph.name = new
    return graph, {"status": "new", "name": new, "display": display_name(new, len(graph.nodes))}


def demo_network() -> NetworkGraph:
    """The demo network exactly as its trained agent learned it (falls back to the built-in template)."""
    from models.uwsn_graph import get_template_topology
    for saved in saved_networks():
        if saved["name"] == DEMO_NAME:
            g = NetworkGraph(name=DEMO_NAME)
            for s in saved["layout"]:
                g.add_node(Node(int(s["id"]), name=s.get("name") or "", role=s["role"], x=s["x"], y=s["y"],
                                depth=s["depth"], energy=float(s.get("energy", 100.0)),
                                max_energy=100.0, tx_range=s["range"]), auto_link=False)
            g.sync_links_with_range()
            if 101 in g.nodes:
                g.failure_config.failed_nodes = [101]
                g.failure_config.failure_time = 15.0
                g.nodes[101].status = "Failed"
            return g
    return get_template_topology(DEMO_NAME)

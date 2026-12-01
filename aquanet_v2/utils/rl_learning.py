"""
rl_learning.py - Simple, explainable view of what the RL agent learned.

The NS-3 simulator (aqua-sim-routing-vbf.cc) keeps, for every node, ONE Q-value
per neighbour:  Q(node -> neighbour) = "how good is it to send my packet to
this neighbour?". It prints these log lines, which this module reads:

  [NBQ-LOADED]  Node=100 Neighbor=101 Q=24.3            (value at start, from the trained agent)
  [NBQ-UPDATE]  Time=5.2 Node=100 Neighbor=101 Event=ACK Reward=8.1
                OnwardBestQ=20 OldQ=0 NewQ=7.83          (one learning step)
  [NBQ-FINAL]   Node=100 Neighbor=101 Q=31.2            (value at end)
  [RL-CANDIDATE-SELECT] ... Node=100 ... Selected=102 ... Explored=0 SelectedQ=..  (a routing decision)

Learning rule (Q-routing):
  Q(me->nb) <- Q + alpha * [ reward + gamma * bestQ(nb) - Q ]
  reward: +5..+10 hop ACK (more progress = more reward), +20 delivered to sink, -20 timeout
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

NUM = r"(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"

RE_LOADED = re.compile(r"\[NBQ-LOADED\]\s+Node=(\d+)\s+Neighbor=(\d+)\s+Q=" + NUM)
RE_FINAL = re.compile(r"\[NBQ-FINAL\]\s+Node=(\d+)\s+Neighbor=(\d+)\s+Q=" + NUM)
RE_UPDATE = re.compile(
    r"\[NBQ-UPDATE\]\s+Time=" + NUM + r"\s+Node=(\d+)\s+Neighbor=(\d+)\s+Event=(\w+)\s+Reward=" + NUM
    + r"\s+OnwardBestQ=" + NUM + r"\s+OldQ=" + NUM + r"\s+NewQ=" + NUM
)
RE_SELECT = re.compile(
    r"\[RL-CANDIDATE-SELECT\]\s+Time=" + NUM + r"\s+Node=(\d+)\s+Packet=(\d+)\s+Mode=(\w+).*?Selected=(\d+)"
    r".*?SelectedRLScore=" + NUM + r"(?:.*?Explored=(\d))?(?:.*?SelectedQ=" + NUM + r")?(?:.*?SelectedHeuristic=" + NUM + r")?"
)
RE_FAULT = re.compile(r"\[RL-FAULT-DETECT\]\s+Time=" + NUM + r"\s+Node=(\d+)\s+FailedNeighbor=(\d+)")
RE_INJECT = re.compile(r"\[FAULT-INJECT\]\s+Time=" + NUM + r"s?\s+Failing NodeAddr=(\d+)")
RE_ENERGY = re.compile(r"Node (\d+) \(([^)]*)\) \| Initial: " + NUM + r" J \| Remaining: " + NUM + r" J \| Consumed: " + NUM + r" J")
RE_SUMMARY = re.compile(r"\[VERIFY-SUMMARY\].*?SourceTX=(\d+)\s+SinkRX=(\d+)\s+PreFailRX=(\d+)\s+PostFail1RX=(\d+)")
RE_SINK_RX = re.compile(r"\[SINK-RX\]\s+PacketUID=(\d+).*?Time=" + NUM)
RE_SOURCE_TX = re.compile(r"\[SOURCE-TX\]\s+PacketUID=(\d+).*?Time=" + NUM)
RE_TOTAL_E = re.compile(r"Total Network Energy Consumed:\s+" + NUM)

EVENT_LABELS = {
    "ACK": "Neighbour confirmed (ACK)",
    "SINK_DELIVERED": "Delivered to sink",
    "TIMEOUT": "No reply (timeout)",
}


def parse_learning_log(log_text: str) -> Dict[str, Any]:
    """Extract everything needed for the simple RL views from one NS-3 log."""
    loaded: Dict[int, Dict[int, float]] = {}
    final: Dict[int, Dict[int, float]] = {}
    updates: List[Dict[str, Any]] = []
    selections: List[Dict[str, Any]] = []
    faults: List[Dict[str, Any]] = []
    injections: List[Dict[str, Any]] = []
    energy: Dict[int, Dict[str, Any]] = {}
    summary: Dict[str, Any] = {}
    total_energy: Optional[float] = None
    ack_timeouts = 0
    sink_rx: List[Dict[str, Any]] = []
    source_tx: List[Dict[str, Any]] = []

    for line in (log_text or "").splitlines():
        if line.startswith("RL ACK Timeout:"):
            ack_timeouts += 1
        elif line.startswith("[SINK-RX]"):
            m = RE_SINK_RX.search(line)
            if m:
                sink_rx.append({"uid": int(m.group(1)), "time": float(m.group(2))})
        elif line.startswith("[SOURCE-TX]"):
            m = RE_SOURCE_TX.search(line)
            if m:
                source_tx.append({"uid": int(m.group(1)), "time": float(m.group(2))})
        elif "[NBQ-UPDATE]" in line:
            m = RE_UPDATE.search(line)
            if m:
                updates.append({
                    "time": float(m.group(1)), "node": int(m.group(2)), "neighbor": int(m.group(3)),
                    "event": m.group(4), "reward": float(m.group(5)), "onward": float(m.group(6)),
                    "old_q": float(m.group(7)), "new_q": float(m.group(8)),
                })
        elif "[RL-CANDIDATE-SELECT]" in line:
            m = RE_SELECT.search(line)
            if m:
                selections.append({
                    "time": float(m.group(1)), "node": int(m.group(2)), "packet": int(m.group(3)),
                    "mode": m.group(4), "selected": int(m.group(5)), "score": float(m.group(6)),
                    "explored": m.group(7) == "1",
                    "q": float(m.group(8)) if m.group(8) is not None else None,
                    "heuristic": float(m.group(9)) if m.group(9) is not None else None,
                })
        elif "[NBQ-LOADED]" in line:
            m = RE_LOADED.search(line)
            if m:
                loaded.setdefault(int(m.group(1)), {})[int(m.group(2))] = float(m.group(3))
        elif "[NBQ-FINAL]" in line:
            m = RE_FINAL.search(line)
            if m:
                final.setdefault(int(m.group(1)), {})[int(m.group(2))] = float(m.group(3))
        elif "[RL-FAULT-DETECT]" in line:
            m = RE_FAULT.search(line)
            if m:
                faults.append({"time": float(m.group(1)), "node": int(m.group(2)), "failed": int(m.group(3))})
        elif "[FAULT-INJECT]" in line:
            m = RE_INJECT.search(line)
            if m:
                injections.append({"time": float(m.group(1)), "node": int(m.group(2))})
        elif "[VERIFY-SUMMARY]" in line:
            m = RE_SUMMARY.search(line)
            if m:
                summary = {"tx": int(m.group(1)), "rx": int(m.group(2)),
                           "pre_fail_rx": int(m.group(3)), "post_fail_rx": int(m.group(4))}
        elif "| Initial:" in line:
            m = RE_ENERGY.search(line)
            if m:
                energy[int(m.group(1))] = {
                    "role": m.group(2), "initial": float(m.group(3)),
                    "remaining": float(m.group(4)), "consumed": float(m.group(5)),
                }
        elif "Total Network Energy Consumed" in line:
            m = RE_TOTAL_E.search(line)
            if m:
                total_energy = float(m.group(1))

    # Recovery time = first fault injected -> first time a node reroutes around it
    recovery_time = None
    if injections:
        t_fail = injections[0]["time"]
        failed_id = injections[0]["node"]
        after = [s for s in selections if s["time"] >= t_fail and s["selected"] != failed_id
                 and any(f["failed"] == failed_id and f["node"] == s["node"] and f["time"] <= s["time"] for f in faults)]
        if after:
            recovery_time = round(after[0]["time"] - t_fail, 3)

    tx = summary.get("tx", 0) or len(source_tx)
    # Count each packet once at the sink (flooding / DBR can deliver several copies of the same packet)
    first_rx: Dict[int, float] = {}
    for r in sink_rx:
        first_rx.setdefault(r["uid"], r["time"])
    rx = len(first_rx) if sink_rx else summary.get("rx", 0)
    duplicates = max(0, len(sink_rx) - len(first_rx))
    # End-to-end delay = time at sink - time sent by the source (same packet UID)
    uid_to_tx = {t["uid"]: t["time"] for t in source_tx}
    delays = [t_rx - uid_to_tx[uid] for uid, t_rx in first_rx.items() if uid in uid_to_tx]
    return {
        "loaded": loaded,
        "final": final,
        "updates": updates,
        "selections": selections,
        "faults": faults,
        "injections": injections,
        "energy": energy,
        "summary": summary,
        "total_energy": total_energy,
        "pdr": round(100.0 * rx / tx, 2) if tx else 0.0,
        "tx": tx,
        "rx": rx,
        "duplicates": duplicates,
        "delivery_times": sorted(first_rx.values()),
        "avg_delay": round(sum(delays) / len(delays), 3) if delays else None,
        "recovery_time": recovery_time,
        "explored_decisions": sum(1 for s in selections if s["explored"]),
        "ack_timeouts": ack_timeouts,
        "trained_start": bool(loaded),
    }


def parse_learning_log_file(path: str) -> Dict[str, Any]:
    if not path or not os.path.isfile(path):
        return parse_learning_log("")
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return parse_learning_log(f.read())


def read_agent_file(path: str) -> Dict[int, Dict[int, float]]:
    """Read the per-node neighbour Q-values from a saved agent file (PER_NODE_V2)."""
    table: Dict[int, Dict[int, float]] = {}
    if not path or not os.path.isfile(path):
        return table
    node = None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            parts = raw.split()
            if not parts:
                continue
            if parts[0] == "NODE" and len(parts) >= 2:
                node = int(parts[1])
                table.setdefault(node, {})
            elif parts[0] == "END":
                node = None
            elif parts[0] == "NBQ" and node is not None and len(parts) >= 3:
                table[node][int(parts[1])] = float(parts[2])
    return table


def q_at_time(start: Dict[int, Dict[int, float]], updates: List[Dict[str, Any]], t: float) -> Dict[int, Dict[int, float]]:
    """Q-values of every node at simulation time t (start values + updates so far)."""
    out = {n: dict(v) for n, v in (start or {}).items()}
    for u in updates:
        if u["time"] > t:
            break
        out.setdefault(u["node"], {})[u["neighbor"]] = u["new_q"]
    return out


def before_after_rows(before: Dict[int, Dict[int, float]], after: Dict[int, Dict[int, float]],
                      failed_nodes: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    """One row per (node, neighbour): Q before, Q after, change and a plain-English meaning."""
    failed = set(failed_nodes or [])
    rows = []
    for node in sorted(set(before) | set(after)):
        nbs = sorted(set(before.get(node, {})) | set(after.get(node, {})))
        for nb in nbs:
            b = before.get(node, {}).get(nb, 0.0)
            a = after.get(node, {}).get(nb, 0.0)
            d = a - b
            if nb in failed and d < 0:
                meaning = "Learned this neighbour failed - avoid it"
            elif d > 1.0:
                meaning = "Good experience - prefer this neighbour"
            elif d < -1.0:
                meaning = "Bad experience - less preferred"
            else:
                meaning = "Little change"
            rows.append({
                "Node": node, "Next hop": nb,
                "Q before": round(b, 2), "Q after": round(a, 2), "Change": round(d, 2),
                "Meaning": meaning,
            })
    return rows


def packet_paths(selections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rebuild each packet's hop-by-hop path from the routing decisions (same packet number at every hop)."""
    by_pkt: Dict[int, List[Dict[str, Any]]] = {}
    for s in selections:
        by_pkt.setdefault(s["packet"], []).append(s)
    paths = []
    for pkt, hops in by_pkt.items():
        hops = sorted(hops, key=lambda h: h["time"])
        path = [hops[0]["node"]]
        for h in hops:
            if h["node"] == path[-1] and h["selected"] not in path:
                path.append(h["selected"])
        paths.append({"packet": pkt, "start": hops[0]["time"], "path": path})
    return sorted(paths, key=lambda p: p["start"])


def route_summary(selections: List[Dict[str, Any]], sink_id: Optional[int], fail_time: Optional[float],
                  failed_nodes: Optional[List[int]] = None) -> Dict[str, List[int]]:
    """Most common complete source->sink route before the failure and after it."""
    failed = set(failed_nodes or [])
    complete = [p for p in packet_paths(selections) if sink_id is None or p["path"][-1] == sink_id]

    def _most_common(items):
        counts: Dict[tuple, int] = {}
        for p in items:
            counts[tuple(p["path"])] = counts.get(tuple(p["path"]), 0) + 1
        return list(max(counts, key=counts.get)) if counts else []

    if fail_time is None:
        return {"before": _most_common(complete), "after": []}
    before = [p for p in complete if p["start"] < fail_time]
    after = [p for p in complete if p["start"] >= fail_time and not (set(p["path"]) & failed)]
    return {"before": _most_common(before), "after": _most_common(after)}


def best_next_hops(q: Dict[int, Dict[int, float]]) -> Dict[int, Optional[int]]:
    return {n: (max(v, key=v.get) if v else None) for n, v in q.items()}


# ---------------------------------------------------------------------------
# Trained agent storage (the "brain" that is carried from one simulation to the next)
# ---------------------------------------------------------------------------
_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_DIR = os.path.join(_APP_DIR, "trained_agent")
TRAINING_DIR = os.path.join(_APP_DIR, "training_runs")


def agent_path_for(topology_name: str) -> str:
    """One trained agent per topology (Q-values only make sense for the same node IDs)."""
    safe = re.sub(r"[^a-zA-Z0-9_]+", "_", topology_name or "network").strip("_").lower()[:40] or "network"
    os.makedirs(AGENT_DIR, exist_ok=True)
    return os.path.join(AGENT_DIR, f"agent_{safe}.txt")


def agent_info(topology_name: str) -> Dict[str, Any]:
    p = agent_path_for(topology_name)
    meta_p = p.replace(".txt", ".json")
    meta = {}
    if os.path.isfile(meta_p):
        try:
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            meta = {}
    return {"path": p, "exists": os.path.isfile(p), "runs_trained": meta.get("runs_trained", 0),
            "last_updated": meta.get("last_updated"), "table": read_agent_file(p)}


def network_signature(graph) -> Dict[str, List]:
    """The sensors and the in-range links of a network. Saved with the agent so the app can
    tell when the network was changed after the agent learned on it."""
    from models.uwsn_graph import NetworkGraph
    g = NetworkGraph.from_dict(graph.to_dict())
    g.sync_links_with_range()
    links = sorted({"-".join(str(x) for x in sorted((l.source_id, l.target_id)))
                    for l in g.links.values() if l.status != "Too far"})
    # layout = each node's place and range: lets the app recognise this network again later (+-5 m)
    layout = [{"id": int(n.id), "role": n.role, "name": n.name, "x": round(float(n.x), 2), "y": round(float(n.y), 2),
               "depth": round(float(n.depth), 2), "range": round(float(n.tx_range), 2), "energy": float(n.energy)}
              for n in sorted(g.nodes.values(), key=lambda n: n.id)]
    return {"nodes": sorted(int(n) for n in g.nodes), "links": links, "layout": layout}


def network_changes(graph) -> Optional[Dict[str, List]]:
    """None if the network still matches the one the agent learned on (or nothing is known).
    Otherwise what changed: added/removed sensors and links."""
    meta_p = agent_path_for(graph.name).replace(".txt", ".json")
    if not os.path.isfile(agent_path_for(graph.name)) or not os.path.isfile(meta_p):
        return None
    try:
        with open(meta_p, "r", encoding="utf-8") as f:
            old = json.load(f).get("signature")
    except Exception:
        return None
    if not old:
        return None
    new = network_signature(graph)
    diff = {
        "nodes_added": sorted(set(new["nodes"]) - set(old["nodes"])),
        "nodes_removed": sorted(set(old["nodes"]) - set(new["nodes"])),
        "links_added": sorted(set(new["links"]) - set(old["links"])),
        "links_removed": sorted(set(old["links"]) - set(new["links"])),
    }
    return diff if any(diff.values()) else None


def bump_agent_meta(topology_name: str, runs_added: int, when: str, signature: Optional[Dict] = None) -> None:
    p = agent_path_for(topology_name).replace(".txt", ".json")
    meta = {"runs_trained": 0}
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            pass
    meta["runs_trained"] = int(meta.get("runs_trained", 0)) + runs_added
    meta["last_updated"] = when
    meta["network_name"] = topology_name
    if signature is not None:
        meta["signature"] = signature
    with open(p, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)


def reset_agent(topology_name: str) -> None:
    p = agent_path_for(topology_name)
    for f in (p, p.replace(".txt", ".json")):
        if os.path.isfile(f):
            os.remove(f)

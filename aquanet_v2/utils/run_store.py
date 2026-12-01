"""
run_store.py - Runs one NS-3 simulation with the RL agent and keeps a simple history.

Every run (a normal simulation or one training episode) is recorded with:
  * Q-values of every node BEFORE the run (empty = untrained agent)
  * Q-values of every node AFTER the run
  * energy of every node before / after, PDR, recovery time, ACK timeouts
  * the full NS-3 log and parsed packet events (for replay)

The trained agent for a topology is the file trained_agent/agent_<topology>.txt.
A run that "learns" overwrites that file with its AFTER Q-values, so the next
simulation starts from what the network has learned so far.
"""

import json
import os
import shutil
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from models.uwsn_graph import NetworkGraph
from utils.ns3_runner import run_ns3_simulation, is_simulation_running
from utils.ns3_results_parser import parse_and_save_run_artifacts
from utils.rl_learning import (
    TRAINING_DIR, agent_path_for, read_agent_file, parse_learning_log_file, bump_agent_meta, network_signature,
)

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_DIR = os.path.join(_APP_DIR, "run_history")
HISTORY_INDEX = os.path.join(HISTORY_DIR, "index.json")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _load_index() -> List[Dict[str, Any]]:
    if not os.path.isfile(HISTORY_INDEX):
        return []
    try:
        with open(HISTORY_INDEX, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_index(items: List[Dict[str, Any]]) -> None:
    os.makedirs(HISTORY_DIR, exist_ok=True)
    tmp = HISTORY_INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)
    os.replace(tmp, HISTORY_INDEX)


def list_runs(kind: Optional[str] = None) -> List[Dict[str, Any]]:
    items = _load_index()
    if kind:
        items = [r for r in items if r.get("kind") == kind]
    return sorted(items, key=lambda r: r.get("serial", 0), reverse=True)


def load_run(run_id: str) -> Optional[Dict[str, Any]]:
    for r in _load_index():
        if r.get("run_id") == run_id:
            p = os.path.join(r["run_dir"], "aquanet_run.json")
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
    return None


def delete_all_history() -> None:
    _save_index([])


def failure_summary(graph: NetworkGraph) -> str:
    fc = graph.failure_config
    if not fc.failed_nodes:
        return "No failure"
    times = {n: (graph.nodes[n].failure_time if n in graph.nodes and graph.nodes[n].failure_time else fc.failure_time)
             for n in fc.failed_nodes}
    if len(set(times.values())) > 1:      # sensors failing one after another
        order = sorted(fc.failed_nodes, key=lambda n: times[n])
        return ", ".join(f"Node {n} at {times[n]:.0f}s" for n in order)
    verb = "fails" if len(fc.failed_nodes) == 1 else "fail"
    return ", ".join(f"Node {n}" for n in fc.failed_nodes) + f" {verb} at {fc.failure_time:.0f}s"


def run_with_agent(
    graph: NetworkGraph,
    packet_count: int = 50,
    packet_interval: float = 1.0,
    seed: int = 1,
    use_trained_agent: bool = True,
    learn: bool = True,
    kind: str = "simulation",
    training_session: Optional[str] = None,
    episode: Optional[int] = None,
    routing: str = "vbf",
    self_healing: bool = True,
    agent_label: Optional[str] = None,
    comparison_id: Optional[str] = None,
    update_agent: bool = True,
) -> Dict[str, Any]:
    """Run NS-3 once. Returns the stored run record (or {'success': False, 'message': ...})."""
    if is_simulation_running():
        return {"success": False, "message": "Another simulation is still running."}

    # Rebuild the network with the current NetworkGraph class. When Streamlit reloads code while the
    # app is open, the graph kept in the session is an object of the OLD class, and the runner's
    # type check would reject it ("Invalid topology argument type").
    graph = NetworkGraph.from_dict(graph.to_dict())

    agent_file = agent_path_for(graph.name)
    is_rl = (routing == "vbf" and self_healing)
    if not is_rl:
        use_trained_agent, learn = False, False
    start_from_agent = use_trained_agent and os.path.isfile(agent_file)
    before_q = read_agent_file(agent_file) if start_from_agent else {}

    os.makedirs(TRAINING_DIR, exist_ok=True)
    pending_save = os.path.join(TRAINING_DIR, f"pending_{uuid.uuid4().hex[:10]}.txt")

    sinks = graph.get_sink_nodes()
    sources = graph.get_valid_source_nodes() or graph.get_source_nodes()
    config = {
        "packet_count": int(packet_count),
        "packet_interval": float(packet_interval),
        "sim_duration": 3.0 + packet_count * packet_interval + 15.0,
        "seed": int(seed),
        "source_node_id": sources[0].id if sources else None,
        "sink_node_id": sinks[0].id if sinks else None,
        "initial_route_mode": "auto",
        "self_healing": bool(self_healing),
        "routing": routing,
        "continuous_learning": bool(learn),
        "rl_weight": 0.4,
        "use_16_states": True,
    }
    if is_rl:
        config["save_qtable_path"] = pending_save
    if start_from_agent:
        config["load_qtable_path"] = agent_file

    label = f"{kind}_{graph.name.lower().replace(' ', '_').replace('-', '_')[:20]}"
    res = run_ns3_simulation(topology=graph, config=config, run_label=label)
    if not res.get("success"):
        if os.path.isfile(pending_save):
            os.remove(pending_save)
        return {"success": False, "message": res.get("message", "Simulation failed."), "raw": res}

    run_dir = res["output_dir"]
    parse_ok, parse_msg, parsed = parse_and_save_run_artifacts(run_dir)
    learning = parse_learning_log_file(os.path.join(run_dir, "simulation.log"))

    # Keep the agent files with the run so it can be replayed later exactly
    after_file = os.path.join(run_dir, "agent_after.txt")
    if os.path.isfile(pending_save):
        shutil.move(pending_save, after_file)
    if start_from_agent:
        shutil.copy(agent_file, os.path.join(run_dir, "agent_before.txt"))
    after_q = read_agent_file(after_file) if os.path.isfile(after_file) else learning.get("final", {})

    # Learning run: the network's agent now remembers this experience
    updated_agent = bool(learn and update_agent and os.path.isfile(after_file))
    if updated_agent:
        shutil.copy(after_file, agent_file)
        bump_agent_meta(graph.name, 1, _now(), signature=network_signature(graph))

    items = _load_index()
    serial = max([r.get("serial", 0) for r in items] + [0]) + 1
    run_id = f"run_{serial:03d}"
    fc = graph.failure_config

    record = {
        "success": True,
        "run_id": run_id,
        "serial": serial,
        "kind": kind,
        "time": _now(),
        "topology_name": graph.name,
        "topology": graph.to_dict(),
        "failure_text": failure_summary(graph),
        "failed_nodes": list(fc.failed_nodes),
        "failure_time": fc.failure_time,
        "packet_count": packet_count,
        "packet_interval": packet_interval,
        "seed": seed,
        "learn": learn,
        "updated_agent": updated_agent,
        "started_trained": start_from_agent,
        "training_session": training_session,
        "episode": episode,
        "run_dir": run_dir,
        "duration_s": res.get("duration_seconds"),
        "routing": routing,
        "self_healing": self_healing,
        "agent_label": agent_label,
        "comparison_id": comparison_id,
        "pdr": learning["pdr"],
        "tx": learning["tx"],
        "rx": learning["rx"],
        "duplicates": learning["duplicates"],
        "avg_delay": learning["avg_delay"],
        "delivery_times": learning["delivery_times"],
        "recovery_time": learning["recovery_time"],
        "total_energy": learning["total_energy"],
        "ack_timeouts": learning["ack_timeouts"],
        "explored_decisions": learning["explored_decisions"],
        "q_before": {str(k): {str(n): q for n, q in v.items()} for k, v in before_q.items()},
        "q_after": {str(k): {str(n): q for n, q in v.items()} for k, v in after_q.items()},
        "energy": {str(k): v for k, v in learning["energy"].items()},
        "q_updates": learning["updates"],
        "selections": learning["selections"],
        "faults": learning["faults"],
        "injections": learning["injections"],
        "parse_ok": parse_ok,
    }
    with open(os.path.join(run_dir, "aquanet_run.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)

    items.append({k: record[k] for k in (
        "run_id", "serial", "kind", "time", "topology_name", "failure_text", "learn", "started_trained",
        "training_session", "episode", "run_dir", "pdr", "tx", "rx", "recovery_time", "total_energy", "ack_timeouts",
        "routing", "agent_label", "comparison_id", "duplicates", "avg_delay", "seed", "updated_agent",
    )})
    _save_index(items)
    record["events"] = (parsed or {}).get("events", [])
    return record


def agent_versions(topology_name: str) -> List[Dict[str, Any]]:
    """
    Every run that changed the trained agent of this network (Simulation or Training), oldest first.
    Version k = the agent as it was right after the k-th such run. Older runs saved before the
    'updated_agent' field existed are inferred: training episodes always update the agent; a learning
    simulation updates it when it started from the trained agent, or when no agent existed yet.
    """
    runs = sorted([r for r in _load_index() if r.get("topology_name") == topology_name],
                  key=lambda r: r.get("serial", 0))
    versions, agent_exists = [], False
    for r in runs:
        if "updated_agent" in r:
            upd = bool(r["updated_agent"])
        elif r.get("kind") == "training":
            upd = True
        elif r.get("kind") == "simulation" and r.get("learn"):
            upd = bool(r.get("started_trained")) or not agent_exists
        else:
            upd = False
        if upd:
            agent_exists = True
            versions.append(r)
    return versions


def load_events(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Packet events for replay (from trace_events.json written by the parser)."""
    p = os.path.join(record.get("run_dir", ""), "trace_events.json")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f).get("events", [])
        except Exception:
            return []
    return []


def q_dict(raw: Dict[str, Dict[str, float]]) -> Dict[int, Dict[int, float]]:
    return {int(k): {int(n): float(q) for n, q in v.items()} for k, v in (raw or {}).items()}

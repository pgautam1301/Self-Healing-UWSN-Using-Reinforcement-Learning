"""
ns3_results_parser.py - Parser for NS-3 Simulation Logs, Metrics, and Event Traces.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Actual NS-3 Results Parser for AquaNet Dashboard
"""

import os
import re
import json
from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime


def parse_detailed_simulation_log(log_text: str) -> Dict[str, Any]:
    """
    Parses full NS-3 stdout/log into structured metrics, event timelines,
    per-node energy records, and packet forwarding traces.
    """
    # 1. Packet TX & RX tracking
    tx_packets = {}  # uid -> tx_time
    rx_packets = {}  # uid -> rx_time
    packet_sizes = {}
    
    # 2. Node failure tracking
    failures = []    # [(fail_time, node_id)]
    
    # 3. Hops and routes tracking
    # uid -> list of (u, v, timestamp, is_reroute, mode)
    hops_by_packet = {}
    
    # 4. Energy tracking
    node_energies = {}  # node_id -> {role, initial, remaining, consumed}
    total_network_energy = 0.0
    
    # 5. Timeline events
    timeline_events = []
    curr_sim_time = 0.0

    lines = log_text.splitlines()

    for idx, line in enumerate(lines):
        # Update current simulation time if timestamp present
        m_time = re.search(r'Time=([0-9\.]+)s?', line)
        if m_time:
            try:
                curr_sim_time = float(m_time.group(1))
            except ValueError:
                pass

        # --- A. Source Packet Transmission ---
        m_tx = re.search(r'\[SOURCE-TX\] PacketUID=(\d+).*?Size=(\d+).*?Time=([0-9\.]+)s', line)
        if m_tx:
            uid = int(m_tx.group(1))
            size = int(m_tx.group(2))
            t = float(m_tx.group(3))
            curr_sim_time = t
            tx_packets[uid] = t
            packet_sizes[uid] = size
            timeline_events.append({
                "time": t,
                "event_type": "PACKET_TX",
                "node": "Node 100 (Source)",
                "packet_uid": uid,
                "description": f"Source generated and injected Packet #{uid} ({size} B)"
            })
            continue

        # --- B. Sink Packet Reception ---
        m_rx = re.search(r'\[SINK-RX\] PacketUID=(\d+).*?Bytes=(\d+).*?Time=([0-9\.]+)s', line)
        if m_rx:
            uid = int(m_rx.group(1))
            bytes_rx = int(m_rx.group(2))
            t = float(m_rx.group(3))
            curr_sim_time = t
            rx_packets[uid] = t
            timeline_events.append({
                "time": t,
                "event_type": "PACKET_RX",
                "node": "Node 199 (Sink)",
                "packet_uid": uid,
                "description": f"Surface Sink successfully delivered Packet #{uid} ({bytes_rx} B)"
            })
            continue

        # --- C. Node Failure Events ---
        m_fail = re.search(r'\[FAULT-INJECT\] Time=([0-9\.]+)s.*?NodeAddr=(\d+)', line)
        if m_fail:
            t = float(m_fail.group(1))
            nid = int(m_fail.group(2))
            curr_sim_time = t
            failures.append((t, nid))
            timeline_events.append({
                "time": t,
                "event_type": "NODE_FAILURE",
                "node": f"Node {nid}",
                "packet_uid": None,
                "description": f"CRITICAL: Node {nid} acoustic transceiver halted (Simulated Fault)"
            })
            continue

        # --- D. Alternate Route Selection / Reroute ---
        m_reroute = re.search(r'\[SELF-HEAL-REROUTE\] Time=([0-9\.]+) Node=(\d+) Packet=(\d+) FailedNeighbor=(\d+).*?NewNextHop=(\d+)', line)
        if m_reroute:
            t = float(m_reroute.group(1))
            u = int(m_reroute.group(2))
            uid = int(m_reroute.group(3))
            failed_nb = int(m_reroute.group(4))
            new_nb = int(m_reroute.group(5))
            curr_sim_time = t
            hops_by_packet.setdefault(uid, []).append((u, new_nb, t, True, "RECOVERY"))
            timeline_events.append({
                "time": t,
                "event_type": "ALTERNATE_ROUTE",
                "node": f"Node {u}",
                "packet_uid": uid,
                "description": f"Self-Healing Reroute: Node {u} bypassed failed Node {failed_nb} -> Selected alternate Node {new_nb}"
            })
            continue

        # --- E. Candidate Evaluation & Selection (Hops) ---
        m_sel = re.search(r'\[RL-CANDIDATE-SELECT\] Time=([0-9\.]+) Node=(\d+) Packet=(\d+) Mode=(\w+).*?Selected=(\d+)', line)
        if m_sel:
            t = float(m_sel.group(1))
            u = int(m_sel.group(2))
            uid = int(m_sel.group(3))
            mode = m_sel.group(4)
            v = int(m_sel.group(5))
            curr_sim_time = t
            # Avoid duplicate if reroute logged it at exact timestamp
            existing = hops_by_packet.get(uid, [])
            if not any(h[0] == u and h[1] == v and abs(h[2] - t) < 0.001 for h in existing):
                hops_by_packet.setdefault(uid, []).append((u, v, t, mode == "RECOVERY", mode))
            continue

        # --- F. Candidate Blacklist / Exclude ---
        m_ex = re.search(r'\[CANDIDATE-EXCLUDE\] Time=([0-9\.]+) Node=(\d+) Packet=(\d+) Candidate=(\d+) Reason=(\w+)', line)
        if m_ex:
            t = float(m_ex.group(1))
            u = int(m_ex.group(2))
            uid = int(m_ex.group(3))
            cand = int(m_ex.group(4))
            reason = m_ex.group(5)
            curr_sim_time = t
            if reason in ["FAILED", "UNAVAILABLE"]:
                timeline_events.append({
                    "time": t,
                    "event_type": "NODE_BLACKLIST",
                    "node": f"Node {u}",
                    "packet_uid": uid,
                    "description": f"Blacklist Exclude: Node {u} excluded Node {cand} (Reason: {reason})"
                })
            continue

        # --- G. Timeout Events ---
        m_to = re.search(r'RL ACK Timeout: Node=(\d+) Packet=(\d+).*?Penalty=([0-9\.\-]+).*?ConsecutiveTimeouts=(\d+)', line)
        if m_to:
            u = int(m_to.group(1))
            uid = int(m_to.group(2))
            pen = m_to.group(3)
            consec = int(m_to.group(4))
            timeline_events.append({
                "time": curr_sim_time,
                "event_type": "TIMEOUT",
                "node": f"Node {u}",
                "packet_uid": uid,
                "description": f"ACK Timeout at Node {u} for Packet #{uid} (Penalty: {pen}, Timeouts: {consec})"
            })
            continue

        # --- H. ACK Feedback ---
        m_ack = re.search(r'RL Feedback (?:Sent|packet received).*?Forwarder=(\d+).*?Receiver=(\d+).*?Packet=(\d+) Status=(\d+)', line)
        if m_ack:
            fwd = int(m_ack.group(1))
            rec = int(m_ack.group(2))
            uid = int(m_ack.group(3))
            st = int(m_ack.group(4))
            st_desc = "Delivery (Sink)" if st == 2 else "Relay Progress"
            timeline_events.append({
                "time": curr_sim_time,
                "event_type": "ACK_FEEDBACK",
                "node": f"Node {fwd}",
                "packet_uid": uid,
                "description": f"Acoustic ACK from Node {rec} to Node {fwd} for Packet #{uid} ({st_desc})"
            })
            continue

        # --- I. Q-Table Updates ---
        m_qu = re.search(r'\[Q-TABLE-UPDATE\] Time=([0-9\.]+) Node=(\d+) State=(\d+) Action=(\d+).*?OldQ=([0-9\.\-]+) NewQ=([0-9\.\-]+) DeltaQ=([0-9\.\-]+)', line)
        if m_qu:
            t = float(m_qu.group(1))
            nid = int(m_qu.group(2))
            s = int(m_qu.group(3))
            a = int(m_qu.group(4))
            old_q = float(m_qu.group(5))
            new_q = float(m_qu.group(6))
            delta = float(m_qu.group(7))
            curr_sim_time = t
            act_names = ["FORWARD", "DEFER", "AVOID"]
            a_name = act_names[a] if a < len(act_names) else f"Action {a}"
            timeline_events.append({
                "time": t,
                "event_type": "Q_UPDATE",
                "node": f"Node {nid}",
                "packet_uid": None,
                "description": f"Bellman Q-Update on Node {nid}: State S{s}, {a_name} -> Q: {old_q:.3f} to {new_q:.3f} (Δ {delta:+.3f})"
            })
            continue

        # --- J. Node Energy Report ---
        m_eng = re.search(r'Node (\d+) \((.*?)\) \| Initial: ([0-9\.]+) J \| Remaining: ([0-9\.]+) J \| Consumed: ([0-9\.]+) J', line)
        if m_eng:
            nid = int(m_eng.group(1))
            node_energies[nid] = {
                "id": nid,
                "role": m_eng.group(2),
                "initial": float(m_eng.group(3)),
                "remaining": float(m_eng.group(4)),
                "consumed": float(m_eng.group(5)),
            }
            continue

        m_tot_eng = re.search(r'Total Network Energy Consumed: ([0-9\.]+) J', line)
        if m_tot_eng:
            total_network_energy = float(m_tot_eng.group(1))
            continue

    # -------------------------------------------------------------------------
    # Metric Calculations
    # -------------------------------------------------------------------------
    source_tx_count = len(tx_packets)
    sink_rx_count = len(rx_packets)
    packets_lost = max(0, source_tx_count - sink_rx_count)
    pdr = round(100.0 * sink_rx_count / source_tx_count, 2) if source_tx_count > 0 else 0.0
    loss_rate = round(100.0 * packets_lost / source_tx_count, 2) if source_tx_count > 0 else 0.0

    # End-to-end delays
    delays = []
    for uid, rx_t in rx_packets.items():
        if uid in tx_packets:
            d = rx_t - tx_packets[uid]
            if d >= 0:
                delays.append(d)
    
    avg_delay = round(sum(delays) / len(delays), 4) if delays else 0.0
    min_delay = round(min(delays), 4) if delays else 0.0
    max_delay = round(max(delays), 4) if delays else 0.0

    # Recovery delays
    recovery_delays = []
    for f_time, f_node in failures:
        post_rx = [t for uid, t in rx_packets.items() if t >= f_time]
        if post_rx:
            rec_delay = min(post_rx) - f_time
            recovery_delays.append(round(rec_delay, 4))

    avg_recovery_delay = round(sum(recovery_delays) / len(recovery_delays), 4) if recovery_delays else 0.0

    # Count of reroutes & Q-updates
    reroute_count = sum(1 for e in timeline_events if e["event_type"] == "ALTERNATE_ROUTE")
    q_update_count = sum(1 for e in timeline_events if e["event_type"] == "Q_UPDATE")
    timeout_count = sum(1 for e in timeline_events if e["event_type"] == "TIMEOUT")
    blacklist_count = sum(1 for e in timeline_events if e["event_type"] == "NODE_BLACKLIST")

    # If total_network_energy wasn't parsed directly, sum consumed
    if total_network_energy == 0.0 and node_energies:
        total_network_energy = sum(n["consumed"] for n in node_energies.values())

    # Sort timeline by time
    timeline_events.sort(key=lambda x: (x["time"] if x["time"] is not None else 0.0))

    # -------------------------------------------------------------------------
    # Route Analysis: Edges traversed
    # -------------------------------------------------------------------------
    # Aggregate edge traversals: (u, v) -> {'total': int, 'normal': int, 'recovery': int, 'post_fail': int}
    fail_time = failures[0][0] if failures else 999999.0
    edge_traversals = {}
    for uid, hops in hops_by_packet.items():
        for u, v, t, is_reroute, mode in hops:
            edge_key = (u, v)
            if edge_key not in edge_traversals:
                edge_traversals[edge_key] = {
                    "u": u, "v": v, "count": 0, "normal": 0, "recovery": 0, "post_fail": 0
                }
            edge_traversals[edge_key]["count"] += 1
            if is_reroute or mode == "RECOVERY":
                edge_traversals[edge_key]["recovery"] += 1
            else:
                edge_traversals[edge_key]["normal"] += 1
            if t >= fail_time:
                edge_traversals[edge_key]["post_fail"] += 1

    return {
        "metrics": {
            "source_tx": source_tx_count,
            "sink_rx": sink_rx_count,
            "packets_lost": packets_lost,
            "pdr": pdr,
            "loss_rate": loss_rate,
            "avg_delay_s": avg_delay,
            "min_delay_s": min_delay,
            "max_delay_s": max_delay,
            "total_energy_j": round(total_network_energy, 4),
            "recovery_delay_s": avg_recovery_delay,
            "recovery_delays_all": recovery_delays,
            "successful_reroutes": reroute_count,
            "q_learning_updates": q_update_count,
            "ack_timeouts": timeout_count,
            "blacklists": blacklist_count,
            "node_failures_count": len(failures),
            "failed_node_ids": [f[1] for f in failures],
        },
        "node_energies": node_energies,
        "failures": failures,
        "timeline_events": timeline_events,
        "hops_by_packet": hops_by_packet,
        "edge_traversals": edge_traversals,
        "delays": delays,
    }


def load_run_full_results(run_dir: str) -> Optional[Dict[str, Any]]:
    """
    Loads and parses all artifacts from a simulation run directory:
    - run_config.json
    - simulation.log
    - parsed_metrics.json (and detailed parsed metrics)
    - custom topology JSON if referenced
    """
    if not os.path.isdir(run_dir):
        return None

    log_path = os.path.join(run_dir, "simulation.log")
    config_path = os.path.join(run_dir, "run_config.json")
    metrics_path = os.path.join(run_dir, "parsed_metrics.json")

    if not os.path.isfile(log_path):
        return None

    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        log_text = f.read()

    # Parse log in detail
    parsed_data = parse_detailed_simulation_log(log_text)

    # Load config if present
    run_config = {}
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                run_config = json.load(f)
        except Exception:
            pass

    # Load topology JSON if referenced in config
    topology_data = None
    topo_path = run_config.get("config", {}).get("topology_path", "")
    if topo_path and os.path.isfile(topo_path):
        try:
            with open(topo_path, "r", encoding="utf-8") as f:
                topology_data = json.load(f)
        except Exception:
            pass

    # Fallback to parsing topology nodes from log INIT-NODE lines if topology JSON not found
    if topology_data is None:
        nodes_from_log = []
        for line in log_text.splitlines():
            m_init = re.search(r'\[INIT-NODE\] ContainerIdx=(\d+) Addr=(\d+) Pos=\(([0-9\.\-]+),([0-9\.\-]+),([0-9\.\-]+)\) Energy=([0-9\.]+)J Range=([0-9\.]+)m Role=(\w+)', line)
            if m_init:
                nodes_from_log.append({
                    "id": int(m_init.group(2)),
                    "name": f"Node {m_init.group(2)}",
                    "role": m_init.group(7),
                    "x": float(m_init.group(3)),
                    "y": float(m_init.group(4)),
                    "z": float(m_init.group(5)),
                    "initial_energy": float(m_init.group(6)),
                    "tx_range": float(m_init.group(7)),
                    "status": "Failed" if m_init.group(7) == "sensor_failed" else "Operational"
                })
        if nodes_from_log:
            topology_data = {
                "nodes": nodes_from_log,
                "links": []
            }

    return {
        "run_dir": run_dir,
        "run_name": os.path.basename(run_dir),
        "config": run_config,
        "metrics": parsed_data["metrics"],
        "node_energies": parsed_data["node_energies"],
        "failures": parsed_data["failures"],
        "timeline_events": parsed_data["timeline_events"],
        "hops_by_packet": parsed_data["hops_by_packet"],
        "edge_traversals": parsed_data["edge_traversals"],
        "delays": parsed_data["delays"],
        "topology_data": topology_data,
        "log_path": log_path,
        "log_text": log_text,
    }

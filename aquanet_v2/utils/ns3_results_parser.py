"""
ns3_results_parser.py - Standalone Parser for NS-3 Simulation Logs & Event Traces.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: AquaNet v2 NS-3 Output Parsing Layer

Converts raw NS-3 stdout / simulation.log into structured, chronologically ordered events,
audited metrics, and RL telemetry without inventing missing data.
"""

import os
import re
import json
from typing import Dict, Any, List, Tuple, Optional, Union


# ---------------------------------------------------------------------------
# Metric Provenance Indicators
# ---------------------------------------------------------------------------
METRIC_REPORTED = "reported"      # Explicitly output by NS-3 binary
METRIC_CALCULATED = "calculated"  # Calculated deterministically from explicit trace events
METRIC_UNAVAILABLE = "unavailable" # Not present in log, cannot be calculated


class NS3LogParser:
    """
    Robust, fault-tolerant parser for NS-3 self-healing simulation logs.
    Extracts packet transmissions, forwardings, ACK timeouts, fault injections,
    self-healing reroutes, sink deliveries, energy reports, and RL telemetry.
    """

    def __init__(self):
        self.warnings: List[str] = []

    def parse(self, log_input: Union[str, os.PathLike], run_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Parses a simulation log from either a file path or raw text string.

        Returns a structured dictionary:
        {
          "run_info": dict,
          "metrics": dict,
          "events": list (chronological packet & network trace events),
          "rl_events": list (RL reward updates, Q-table transitions),
          "node_energy": dict (per-node initial, remaining, consumed energy),
          "q_table": dict (final state-action values if dumped),
          "warnings": list,
          "parse_summary": dict
        }
        """
        self.warnings = []
        raw_text, source_path = self._load_log_text(log_input)

        if not raw_text or not raw_text.strip():
            self.warnings.append("Log input is completely empty.")
            return self._empty_result(source_path, run_id)

        lines = raw_text.splitlines()

        # Data collection containers
        run_info: Dict[str, Any] = {
            "run_id": run_id or "",
            "log_source": source_path or "string_buffer",
            "line_count": len(lines),
            "scenario": "unknown",
            "seed": None,
            "sim_duration_requested": None,
            "traffic_load": "unknown",
            "state_model": "unknown",
            "continuous_learning": None,
            "rl_weight": None,
            "self_healing": None
        }

        events: List[Dict[str, Any]] = []
        rl_events: List[Dict[str, Any]] = []
        q_updates: List[Dict[str, Any]] = []
        cand_q_updates: List[Dict[str, Any]] = []
        node_energy: Dict[int, Dict[str, Any]] = {}
        q_table: Dict[int, Dict[str, float]] = {}
        state_visits: Dict[int, int] = {}

        # Raw event registries for metric calculations
        source_tx_times: Dict[int, float] = {}  # packet_uid -> tx_timestamp
        sink_rx_times: Dict[int, float] = {}    # packet_uid -> rx_timestamp
        packet_sizes: Dict[int, int] = {}       # packet_uid -> byte size
        fault_injections: List[Dict[str, Any]] = []
        fault_detections: List[Dict[str, Any]] = []
        reroute_events: List[Dict[str, Any]] = []
        ack_timeouts: List[Dict[str, Any]] = []
        ack_feedbacks: List[Dict[str, Any]] = []

        total_energy_consumed_reported: Optional[float] = None
        verify_summary_found = False
        summary_tx: Optional[int] = None
        summary_rx: Optional[int] = None
        summary_pre_fail_rx: Optional[int] = None
        summary_post_fail1_rx: Optional[int] = None

        curr_time = 0.0

        for line_num, line in enumerate(lines, start=1):
            sline = line.strip()
            if not sline:
                continue

            # Track simulation time from any line containing Time=Xs
            m_time = re.search(r"Time=([0-9\.]+)s?", sline)
            if m_time:
                try:
                    curr_time = float(m_time.group(1))
                except ValueError:
                    pass

            # -------------------------------------------------------------
            # 1. Simulation Configuration & Mode Header
            # -------------------------------------------------------------
            if "[SIM-MODE]" in sline:
                self._parse_sim_mode(sline, run_info)
                continue

            # -------------------------------------------------------------
            # 2. Source Packet Transmission: [SOURCE-TX] PacketUID=6 Size=154 Time=5s
            # -------------------------------------------------------------
            if "[SOURCE-TX]" in sline:
                m_stx = re.search(r"\[SOURCE-TX\]\s+PacketUID=(\d+)\s+Size=(\d+)\s+Time=([0-9\.]+)s?", sline)
                if m_stx:
                    uid = int(m_stx.group(1))
                    sz = int(m_stx.group(2))
                    t = float(m_stx.group(3))
                    curr_time = t
                    source_tx_times[uid] = t
                    packet_sizes[uid] = sz
                    events.append({
                        "event_type": "SOURCE_TX",
                        "time": t,
                        "packet_uid": uid,
                        "node_id": None,  # Will be mapped to source node if known
                        "size_bytes": sz,
                        "details": f"Source transmitted Packet #{uid} ({sz} bytes)"
                    })
                else:
                    self.warnings.append(f"Line {line_num}: Malformed [SOURCE-TX] line: '{sline}'")
                continue

            # -------------------------------------------------------------
            # 3. Next-Hop Selection: [RL-CANDIDATE-SELECT] Time=5 Node=100 Packet=6 Mode=NORMAL ... Selected=101
            # -------------------------------------------------------------
            if "[RL-CANDIDATE-SELECT]" in sline:
                m_sel = re.search(
                    r"\[RL-CANDIDATE-SELECT\]\s+Time=([0-9\.]+)\s+Node=(\d+)\s+Packet=(\d+)\s+Mode=(\w+).*?Selected=(\d+).*?SelectedRLScore=([0-9\.\-]+)",
                    sline
                )
                if m_sel:
                    t = float(m_sel.group(1))
                    nid = int(m_sel.group(2))
                    p_uid = int(m_sel.group(3))
                    mode = m_sel.group(4)
                    selected_hop = int(m_sel.group(5))
                    score = float(m_sel.group(6))
                    events.append({
                        "event_type": "CANDIDATE_SELECT",
                        "time": t,
                        "packet_uid": p_uid,
                        "node_id": nid,
                        "next_hop": selected_hop,
                        "mode": mode,
                        "score": score,
                        "details": f"Node {nid} selected next hop Node {selected_hop} (RLScore={score:.4f}, Mode={mode})"
                    })
                continue

            # -------------------------------------------------------------
            # 4. Sink Packet Reception: [SINK-RX] PacketUID=6 Bytes=154 Time=5.78395s
            # -------------------------------------------------------------
            if "[SINK-RX]" in sline:
                m_srx = re.search(r"\[SINK-RX\]\s+PacketUID=(\d+)\s+Bytes=(\d+)\s+Time=([0-9\.]+)s?", sline)
                if m_srx:
                    uid = int(m_srx.group(1))
                    sz = int(m_srx.group(2))
                    t = float(m_srx.group(3))
                    curr_time = t
                    sink_rx_times[uid] = t
                    events.append({
                        "event_type": "SINK_RX",
                        "time": t,
                        "packet_uid": uid,
                        "node_id": None,  # Will be mapped to sink node if known
                        "size_bytes": sz,
                        "details": f"Surface Sink successfully received Packet #{uid} ({sz} bytes)"
                    })
                else:
                    self.warnings.append(f"Line {line_num}: Malformed [SINK-RX] line: '{sline}'")
                continue

            # -------------------------------------------------------------
            # 5. Fault Injection: *** [FAULT-INJECT] Time=25s Failing NodeAddr=101 ***
            # -------------------------------------------------------------
            if "[FAULT-INJECT]" in sline:
                m_finj = re.search(r"\[FAULT-INJECT\]\s+Time=([0-9\.]+)s?\s+Failing NodeAddr=(\d+)", sline)
                if m_finj:
                    t = float(m_finj.group(1))
                    nid = int(m_finj.group(2))
                    curr_time = t
                    finj_dict = {"time": t, "node_id": nid}
                    fault_injections.append(finj_dict)
                    events.append({
                        "event_type": "FAULT_INJECT",
                        "time": t,
                        "packet_uid": None,
                        "node_id": nid,
                        "details": f"Simulated hardware failure injected on Node {nid}"
                    })
                continue

            # -------------------------------------------------------------
            # 6. Fault Detection: [RL-FAULT-DETECT] Time=29.5 Node=100 FailedNeighbor=101 ...
            # -------------------------------------------------------------
            if "[RL-FAULT-DETECT]" in sline:
                m_fdet = re.search(
                    r"\[RL-FAULT-DETECT\]\s+Time=([0-9\.]+)\s+Node=(\d+)\s+FailedNeighbor=(\d+)\s+ConsecutiveTimeouts=(\d+)",
                    sline
                )
                if m_fdet:
                    t = float(m_fdet.group(1))
                    nid = int(m_fdet.group(2))
                    fnid = int(m_fdet.group(3))
                    ct = int(m_fdet.group(4))
                    curr_time = t
                    fdet_dict = {"time": t, "node_id": nid, "failed_neighbor": fnid, "consecutive_timeouts": ct}
                    fault_detections.append(fdet_dict)
                    events.append({
                        "event_type": "FAULT_DETECT",
                        "time": t,
                        "packet_uid": None,
                        "node_id": nid,
                        "failed_neighbor": fnid,
                        "consecutive_timeouts": ct,
                        "details": f"Node {nid} detected failure of neighbor Node {fnid} ({ct} consecutive timeouts)"
                    })
                continue

            # -------------------------------------------------------------
            # 7. Self-Healing Reroute: [SELF-HEAL-REROUTE] Time=27.5 Node=100 Packet=53 FailedNeighbor=101 ... NewNextHop=102
            # -------------------------------------------------------------
            if "[SELF-HEAL-REROUTE]" in sline:
                m_reroute = re.search(
                    r"\[SELF-HEAL-REROUTE\]\s+Time=([0-9\.]+)\s+Node=(\d+)\s+Packet=(\d+)\s+FailedNeighbor=(\d+).*?NewNextHop=(\d+).*?AltRLScore=([0-9\.\-]+)",
                    sline
                )
                if m_reroute:
                    t = float(m_reroute.group(1))
                    nid = int(m_reroute.group(2))
                    p_uid = int(m_reroute.group(3))
                    fnid = int(m_reroute.group(4))
                    nhop = int(m_reroute.group(5))
                    score = float(m_reroute.group(6))
                    rr_dict = {
                        "time": t,
                        "node_id": nid,
                        "packet_uid": p_uid,
                        "failed_neighbor": fnid,
                        "new_next_hop": nhop,
                        "alt_score": score
                    }
                    reroute_events.append(rr_dict)
                    events.append({
                        "event_type": "SELF_HEAL_REROUTE",
                        "time": t,
                        "packet_uid": p_uid,
                        "node_id": nid,
                        "failed_neighbor": fnid,
                        "next_hop": nhop,
                        "score": score,
                        "details": f"Node {nid} rerouted Packet #{p_uid} around failed Node {fnid} -> New Next Hop: Node {nhop}"
                    })
                continue

            # -------------------------------------------------------------
            # 8. ACK Timeout: RL ACK Timeout: Node=100 Packet=53 Action=0 Penalty=-8 ConsecutiveTimeouts=1
            # -------------------------------------------------------------
            if "RL ACK Timeout:" in sline:
                m_to = re.search(
                    r"RL ACK Timeout:\s+Node=(\d+)\s+Packet=(\d+)\s+Action=(\d+)\s+Penalty=([0-9\.\-]+)\s+ConsecutiveTimeouts=(\d+)",
                    sline
                )
                if m_to:
                    nid = int(m_to.group(1))
                    p_uid = int(m_to.group(2))
                    act = int(m_to.group(3))
                    pen = float(m_to.group(4))
                    ct = int(m_to.group(5))
                    to_dict = {
                        "time": curr_time,
                        "node_id": nid,
                        "packet_uid": p_uid,
                        "action": act,
                        "penalty": pen,
                        "consecutive_timeouts": ct
                    }
                    ack_timeouts.append(to_dict)
                    events.append({
                        "event_type": "ACK_TIMEOUT",
                        "time": curr_time,
                        "packet_uid": p_uid,
                        "node_id": nid,
                        "details": f"ACK timeout at Node {nid} for Packet #{p_uid} (Consecutive: {ct}, Penalty: {pen})"
                    })
                continue

            # -------------------------------------------------------------
            # 9. ACK Feedback Reception: DEBUG FEEDBACK: CurrentNode=100 Forwarder=100 Packet=6 Status=1
            # -------------------------------------------------------------
            if "DEBUG FEEDBACK:" in sline:
                m_fb = re.search(r"CurrentNode=(\d+)\s+Forwarder=(\d+)\s+Packet=(\d+)\s+Status=(\d+)", sline)
                if m_fb:
                    cnid = int(m_fb.group(1))
                    fnid = int(m_fb.group(2))
                    p_uid = int(m_fb.group(3))
                    stat = int(m_fb.group(4))
                    ack_feedbacks.append({
                        "time": curr_time,
                        "node_id": cnid,
                        "forwarder": fnid,
                        "packet_uid": p_uid,
                        "status": stat
                    })
                    events.append({
                        "event_type": "ACK_RECV",
                        "time": curr_time,
                        "packet_uid": p_uid,
                        "node_id": cnid,
                        "status": stat,
                        "details": f"Node {cnid} received ACK feedback for Packet #{p_uid} (Status: {stat})"
                    })
                continue

            # -------------------------------------------------------------
            # 10. RL Learning & Reward Events
            # [ENV-REWARD] Time=5.28527 Node=0 State=1 Action=0 Reward=7.86556 NextState=1 ...
            # -------------------------------------------------------------
            if "[ENV-REWARD]" in sline:
                m_rew = re.search(
                    r"\[ENV-REWARD\]\s+Time=([0-9\.]+)\s+Node=(\d+)\s+State=(\d+)\s+Action=(\d+)\s+Reward=([0-9\.\-]+)\s+NextState=(\d+)\s+CumReward=([0-9\.\-]+)",
                    sline
                )
                if m_rew:
                    t = float(m_rew.group(1))
                    nid = int(m_rew.group(2))
                    s = int(m_rew.group(3))
                    a = int(m_rew.group(4))
                    r = float(m_rew.group(5))
                    ns = int(m_rew.group(6))
                    cr = float(m_rew.group(7))
                    rl_events.append({
                        "time": t,
                        "node_id": nid,
                        "state": s,
                        "action": a,
                        "reward": r,
                        "next_state": ns,
                        "cumulative_reward": cr
                    })
                continue

            # -------------------------------------------------------------
            # 10b. Real Q-Table Bellman Updates:
            # [Q-TABLE-UPDATE] Time=5.36115 Node=0 State=1 Action=0 Reward=8.63643 NextState=1 OldQ=0 NewQ=0.863643 DeltaQ=0.863643 CumReward=8.63643 TotalUpdates=1
            # -------------------------------------------------------------
            if "[Q-TABLE-UPDATE]" in sline:
                m_qupd = re.search(
                    r"\[Q-TABLE-UPDATE\]\s+Time=([0-9\.]+)s?\s+Node=(\d+)\s+State=(\d+)\s+Action=(\d+)\s+Reward=([0-9\.\-]+)\s+NextState=(\d+)\s+OldQ=([0-9\.\-]+)\s+NewQ=([0-9\.\-]+)\s+DeltaQ=([0-9\.\-]+)\s+CumReward=([0-9\.\-]+)\s+TotalUpdates=(\d+)",
                    sline
                )
                if m_qupd:
                    q_updates.append({
                        "time": float(m_qupd.group(1)),
                        "node_id": int(m_qupd.group(2)),
                        "state": int(m_qupd.group(3)),
                        "action": int(m_qupd.group(4)),
                        "reward": float(m_qupd.group(5)),
                        "next_state": int(m_qupd.group(6)),
                        "old_q": float(m_qupd.group(7)),
                        "new_q": float(m_qupd.group(8)),
                        "delta_q": float(m_qupd.group(9)),
                        "cumulative_reward": float(m_qupd.group(10)),
                        "total_updates": int(m_qupd.group(11))
                    })
                continue

            # -------------------------------------------------------------
            # 10c. Candidate / Neighbor Specific Q Diagnostics:
            # [CAND-Q-UPDATE] Time=5.36115 Node=100 CandState=23 OldQ=0 NewQ=0.863643 Neighbor=101 OldNbQ=0 NewNbQ=0.863643 Reward=8.63643
            # -------------------------------------------------------------
            if "[CAND-Q-UPDATE]" in sline:
                m_cand = re.search(
                    r"\[CAND-Q-UPDATE\]\s+Time=([0-9\.]+)s?\s+Node=(\d+)\s+CandState=([-0-9]+)\s+OldQ=([0-9\.\-]+)\s+NewQ=([0-9\.\-]+)\s+Neighbor=(\d+)\s+Old(?:Nb|Neighbor)Q=([0-9\.\-]+)\s+New(?:Nb|Neighbor)Q=([0-9\.\-]+)\s+Reward=([0-9\.\-]+)",
                    sline
                )
                if m_cand:
                    cand_q_updates.append({
                        "time": float(m_cand.group(1)),
                        "node_id": int(m_cand.group(2)),
                        "cand_state": int(m_cand.group(3)),
                        "old_q": float(m_cand.group(4)),
                        "new_q": float(m_cand.group(5)),
                        "neighbor_id": int(m_cand.group(6)),
                        "old_neighbor_q": float(m_cand.group(7)),
                        "new_neighbor_q": float(m_cand.group(8)),
                        "reward": float(m_cand.group(9))
                    })
                continue

            # -------------------------------------------------------------
            # 11. Per-Node Energy Consumption Report
            # Node 100 (source) | Initial: 100 J | Remaining: 94.6465 J | Consumed: 5.35352 J
            # -------------------------------------------------------------
            if "Initial:" in sline and "Remaining:" in sline and "Consumed:" in sline:
                m_eng = re.search(
                    r"Node\s+(\d+)\s*\((.*?)\)\s*\|\s*Initial:\s*([0-9\.]+)\s*J\s*\|\s*Remaining:\s*([0-9\.]+)\s*J\s*\|\s*Consumed:\s*([0-9\.]+)\s*J",
                    sline
                )
                if m_eng:
                    nid = int(m_eng.group(1))
                    role = m_eng.group(2).strip()
                    e_init = float(m_eng.group(3))
                    e_rem = float(m_eng.group(4))
                    e_con = float(m_eng.group(5))
                    node_energy[nid] = {
                        "role": role,
                        "initial_joules": e_init,
                        "remaining_joules": e_rem,
                        "consumed_joules": e_con
                    }
                continue

            # Total Network Energy Consumed: 37.744 J
            if "Total Network Energy Consumed:" in sline:
                m_teng = re.search(r"Total Network Energy Consumed:\s*([0-9\.]+)\s*J", sline)
                if m_teng:
                    total_energy_consumed_reported = float(m_teng.group(1))
                continue

            # -------------------------------------------------------------
            # 12. Verification Summary Line
            # [VERIFY-SUMMARY] Scenario=custom SelfHealing=ON SourceTX=26 SinkRX=25 PreFailRX=9 PostFail1RX=16 ...
            # -------------------------------------------------------------
            if "[VERIFY-SUMMARY]" in sline:
                verify_summary_found = True
                m_stx_sum = re.search(r"SourceTX=(\d+)", sline)
                m_srx_sum = re.search(r"SinkRX=(\d+)", sline)
                m_pre_sum = re.search(r"PreFailRX=(\d+)", sline)
                m_post_sum = re.search(r"PostFail1RX=(\d+)", sline)
                if m_stx_sum: summary_tx = int(m_stx_sum.group(1))
                if m_srx_sum: summary_rx = int(m_srx_sum.group(1))
                if m_pre_sum: summary_pre_fail_rx = int(m_pre_sum.group(1))
                if m_post_sum: summary_post_fail1_rx = int(m_post_sum.group(1))
                continue

            # -------------------------------------------------------------
            # 13. Q-Table Values & State Visits Dump
            # State 1: FWD=17.281 DEF=0 AVD=0
            # State 1: Visits=10
            # -------------------------------------------------------------
            if "FWD=" in sline and "DEF=" in sline and "AVD=" in sline:
                m_q = re.search(r"State\s+(\d+):\s+FWD=([0-9\.\-]+)\s+DEF=([0-9\.\-]+)\s+AVD=([0-9\.\-]+)", sline)
                if m_q:
                    s_id = int(m_q.group(1))
                    q_table[s_id] = {
                        "FWD": float(m_q.group(2)),
                        "DEF": float(m_q.group(3)),
                        "AVD": float(m_q.group(4))
                    }
                continue

            if "Visits=" in sline:
                m_v = re.search(r"State\s+(\d+):\s+Visits=(\d+)", sline)
                if m_v:
                    s_id = int(m_v.group(1))
                    state_visits[s_id] = int(m_v.group(2))
                continue

        # Sort events deterministically by simulation timestamp
        events.sort(key=lambda ev: (ev["time"], ev.get("packet_uid") or 0))

        # -------------------------------------------------------------
        # Metrics Calculation & Provenance Assignment
        # -------------------------------------------------------------
        metrics = self._calculate_metrics(
            source_tx_times=source_tx_times,
            sink_rx_times=sink_rx_times,
            summary_tx=summary_tx,
            summary_rx=summary_rx,
            summary_pre_fail_rx=summary_pre_fail_rx,
            summary_post_fail1_rx=summary_post_fail1_rx,
            fault_injections=fault_injections,
            fault_detections=fault_detections,
            reroute_events=reroute_events,
            ack_timeouts=ack_timeouts,
            total_energy_consumed_reported=total_energy_consumed_reported,
            node_energy=node_energy
        )

        observed_routes = extract_observed_routes(events)

        parse_summary = {
            "total_lines_parsed": len(lines),
            "total_events_extracted": len(events),
            "total_rl_events_extracted": len(rl_events),
            "total_q_updates_extracted": len(q_updates),
            "total_cand_q_updates_extracted": len(cand_q_updates),
            "node_energies_recorded": len(node_energy),
            "q_table_states_extracted": len(q_table),
            "has_verify_summary": verify_summary_found
        }

        return {
            "run_info": run_info,
            "metrics": metrics,
            "events": events,
            "rl_events": rl_events,
            "q_updates": q_updates,
            "cand_q_updates": cand_q_updates,
            "node_energy": node_energy,
            "q_table": q_table,
            "state_visits": state_visits,
            "observed_routes": observed_routes,
            "warnings": self.warnings,
            "parse_summary": parse_summary
        }

    # -----------------------------------------------------------------------
    # Helper Methods
    # -----------------------------------------------------------------------
    def _load_log_text(self, log_input: Union[str, os.PathLike]) -> Tuple[str, Optional[str]]:
        """Loads log text either from a file or directly from string buffer."""
        if isinstance(log_input, str) and (os.path.isfile(log_input) or ("\n" not in log_input and len(log_input) < 300)):
            if os.path.isfile(log_input):
                try:
                    with open(log_input, "r", encoding="utf-8", errors="replace") as f:
                        return f.read(), os.path.abspath(log_input)
                except Exception as e:
                    self.warnings.append(f"Failed to read file '{log_input}': {str(e)}")
                    return "", os.path.abspath(log_input)
        return str(log_input), None

    def _parse_sim_mode(self, sline: str, run_info: Dict[str, Any]):
        """Parses [SIM-MODE] configuration header."""
        for token in sline.replace("[SIM-MODE]", "").split():
            if "=" in token:
                k, v = token.split("=", 1)
                k_lower = k.lower()
                if k_lower == "scenario": run_info["scenario"] = v
                elif k_lower == "run":
                    try: run_info["seed"] = int(v)
                    except ValueError: pass
                elif k_lower == "rlweight":
                    try: run_info["rl_weight"] = float(v)
                    except ValueError: pass
                elif k_lower == "statemodel": run_info["state_model"] = v
                elif k_lower == "continuouslearning": run_info["continuous_learning"] = (v.upper() == "TRUE")
                elif k_lower == "traffic": run_info["traffic_load"] = v
                elif k_lower == "packetcount":
                    try: run_info["packet_count_requested"] = int(v)
                    except ValueError: pass
                elif k_lower == "packetinterval":
                    try: run_info["packet_interval_s"] = float(v)
                    except ValueError: pass
                elif k_lower == "simstop":
                    try: run_info["sim_duration_requested"] = float(v)
                    except ValueError: pass
                elif k_lower == "selfhealing": run_info["self_healing"] = (v.upper() in ("TRUE", "ON"))

    def _calculate_metrics(
        self,
        source_tx_times: Dict[int, float],
        sink_rx_times: Dict[int, float],
        summary_tx: Optional[int],
        summary_rx: Optional[int],
        summary_pre_fail_rx: Optional[int],
        summary_post_fail1_rx: Optional[int],
        fault_injections: List[Dict[str, Any]],
        fault_detections: List[Dict[str, Any]],
        reroute_events: List[Dict[str, Any]],
        ack_timeouts: List[Dict[str, Any]],
        total_energy_consumed_reported: Optional[float],
        node_energy: Dict[int, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Calculates derived metrics and explicitly tags their provenance."""
        metrics: Dict[str, Any] = {}

        # 1. Source Packets Transmitted
        if summary_tx is not None:
            tx_count = summary_tx
            tx_source = METRIC_REPORTED
        elif source_tx_times:
            tx_count = len(source_tx_times)
            tx_source = METRIC_CALCULATED
        else:
            tx_count = 0
            tx_source = METRIC_UNAVAILABLE

        metrics["source_tx"] = {
            "value": tx_count,
            "provenance": tx_source,
            "description": "Total packets injected at Source application"
        }

        # 2. Sink Packets Delivered
        if summary_rx is not None:
            rx_count = summary_rx
            rx_source = METRIC_REPORTED
        elif sink_rx_times:
            rx_count = len(sink_rx_times)
            rx_source = METRIC_CALCULATED
        else:
            rx_count = 0
            rx_source = METRIC_UNAVAILABLE

        metrics["sink_rx"] = {
            "value": rx_count,
            "provenance": rx_source,
            "description": "Total packets successfully delivered to Surface Sink"
        }

        # 3. Packet Delivery Ratio (PDR)
        if tx_count > 0:
            pdr_val = round((rx_count / tx_count) * 100.0, 2)
            pdr_prov = METRIC_CALCULATED
        else:
            pdr_val = 0.0
            pdr_prov = METRIC_UNAVAILABLE

        metrics["pdr"] = {
            "value": pdr_val,
            "unit": "%",
            "provenance": pdr_prov,
            "description": "Packet Delivery Ratio: (sink_rx / source_tx) * 100%"
        }

        # 4. Packet Loss
        if tx_count > 0:
            loss_val = max(0, tx_count - rx_count)
            loss_prov = METRIC_CALCULATED
        else:
            loss_val = 0
            loss_prov = METRIC_UNAVAILABLE

        metrics["packet_loss"] = {
            "value": loss_val,
            "provenance": loss_prov,
            "description": "Undelivered or timed-out packets: source_tx - sink_rx"
        }

        # 5. End-to-End Latency (calculated strictly from matched Packet UIDs)
        latencies = []
        for uid, t_rx in sink_rx_times.items():
            if uid in source_tx_times:
                lat = t_rx - source_tx_times[uid]
                if lat >= 0:
                    latencies.append(lat)

        if latencies:
            metrics["avg_latency"] = {
                "value": round(sum(latencies) / len(latencies), 4),
                "min": round(min(latencies), 4),
                "max": round(max(latencies), 4),
                "unit": "seconds",
                "provenance": METRIC_CALCULATED,
                "description": f"Mean 1-way acoustic latency across {len(latencies)} delivered packets"
            }
        else:
            metrics["avg_latency"] = {
                "value": None,
                "provenance": METRIC_UNAVAILABLE,
                "description": "Could not match source TX and sink RX timestamps"
            }

        # 6. Fault & Recovery Metrics
        if fault_injections:
            t_fail = fault_injections[0]["time"]
            failed_node = fault_injections[0]["node_id"]

            metrics["injected_failure"] = {
                "time": t_fail,
                "node_id": failed_node,
                "provenance": METRIC_REPORTED,
                "description": f"Hardware transceiver outage injected on Node {failed_node} at t={t_fail}s"
            }

            # Recovery Time: Time from failure injection to first successful post-failure delivery
            post_fail_deliveries = [t for uid, t in sink_rx_times.items() if t >= t_fail]
            if post_fail_deliveries:
                first_post_fail_delivery = min(post_fail_deliveries)
                rec_time = round(first_post_fail_delivery - t_fail, 3)
                metrics["recovery_time"] = {
                    "value": rec_time,
                    "first_delivery_time": first_post_fail_delivery,
                    "unit": "seconds",
                    "provenance": METRIC_CALCULATED,
                    "description": f"Elapsed time from fault (t={t_fail}s) to first post-failure delivery (t={first_post_fail_delivery}s)"
                }
            else:
                metrics["recovery_time"] = {
                    "value": None,
                    "provenance": METRIC_UNAVAILABLE,
                    "description": "No post-failure packets successfully delivered to sink"
                }
        else:
            metrics["injected_failure"] = {
                "value": None,
                "provenance": METRIC_UNAVAILABLE,
                "description": "No fault injection events found in log"
            }
            metrics["recovery_time"] = {
                "value": 0.0,
                "provenance": METRIC_CALCULATED,
                "description": "No failure occurred; nominal operation maintained"
            }

        # 7. Route Changes & Fault Detections
        metrics["route_changes"] = {
            "value": len(reroute_events),
            "provenance": METRIC_CALCULATED,
            "description": f"Number of [SELF-HEAL-REROUTE] decisions executed"
        }

        metrics["fault_detections"] = {
            "value": len(fault_detections),
            "provenance": METRIC_CALCULATED,
            "description": f"Number of [RL-FAULT-DETECT] trigger events"
        }

        metrics["ack_timeouts"] = {
            "value": len(ack_timeouts),
            "provenance": METRIC_CALCULATED,
            "description": f"Total ACK timeout penalties logged"
        }

        # 8. Energy Dissipation
        if total_energy_consumed_reported is not None:
            metrics["total_energy_consumed"] = {
                "value": round(total_energy_consumed_reported, 4),
                "unit": "Joules",
                "provenance": METRIC_REPORTED,
                "description": "Total acoustic network energy consumed across all nodes"
            }
        elif node_energy:
            total_calc = sum(n["consumed_joules"] for n in node_energy.values())
            metrics["total_energy_consumed"] = {
                "value": round(total_calc, 4),
                "unit": "Joules",
                "provenance": METRIC_CALCULATED,
                "description": "Sum of per-node consumed energy reports"
            }
        else:
            metrics["total_energy_consumed"] = {
                "value": None,
                "provenance": METRIC_UNAVAILABLE,
                "description": "No node energy reports found in simulation output"
            }

        return metrics

    def _empty_result(self, source_path: Optional[str], run_id: Optional[str]) -> Dict[str, Any]:
        """Returns structured container for empty/unreadable logs."""
        return {
            "run_info": {"run_id": run_id or "", "log_source": source_path or "empty"},
            "metrics": {
                "source_tx": {"value": 0, "provenance": METRIC_UNAVAILABLE},
                "sink_rx": {"value": 0, "provenance": METRIC_UNAVAILABLE},
                "pdr": {"value": 0.0, "provenance": METRIC_UNAVAILABLE},
                "packet_loss": {"value": 0, "provenance": METRIC_UNAVAILABLE},
                "avg_latency": {"value": None, "provenance": METRIC_UNAVAILABLE},
                "recovery_time": {"value": None, "provenance": METRIC_UNAVAILABLE},
                "total_energy_consumed": {"value": None, "provenance": METRIC_UNAVAILABLE}
            },
            "events": [],
            "rl_events": [],
            "q_updates": [],
            "cand_q_updates": [],
            "node_energy": {},
            "q_table": {},
            "state_visits": {},
            "observed_routes": {
                "initial_observed_route": [],
                "alternate_observed_route": [],
                "current_observed_route": [],
                "reroute_decisions": [],
                "observed_route_events": []
            },
            "warnings": self.warnings,
            "parse_summary": {"total_lines_parsed": 0, "total_events_extracted": 0, "total_q_updates_extracted": 0}
        }


def extract_observed_routes(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Reconstructs authentic observed forwarding routes strictly from NS-3 trace events
    (CANDIDATE_SELECT, SELF_HEAL_REROUTE, FAULT_INJECT, SINK_RX).
    Never invents or fabricates missing hops.
    """
    if not events:
        return {
            "initial_observed_route": [],
            "alternate_observed_route": [],
            "current_observed_route": [],
            "reroute_decisions": [],
            "observed_route_events": []
        }

    # Find first fault injection time if any
    fault_times = [e.get("time", 0.0) for e in events if e.get("event_type") == "FAULT_INJECT"]
    first_fault_time = min(fault_times) if fault_times else None

    packet_hops: Dict[int, List[int]] = {}
    packet_order: List[int] = []
    packet_first_time: Dict[int, float] = {}
    packet_had_reroute: Dict[int, bool] = {}
    reroute_decisions: List[Dict[str, Any]] = []
    observed_route_events: List[Dict[str, Any]] = []

    for ev in events:
        etype = ev.get("event_type")
        p_uid = ev.get("packet_uid")
        t = ev.get("time", 0.0)

        if etype in ("CANDIDATE_SELECT", "SELF_HEAL_REROUTE") and p_uid is not None:
            nid = ev.get("node_id")
            nhop = ev.get("next_hop")
            if nid is not None and nhop is not None:
                if p_uid not in packet_hops:
                    packet_hops[p_uid] = []
                    packet_order.append(p_uid)
                    packet_first_time[p_uid] = t
                    packet_had_reroute[p_uid] = False

                path = packet_hops[p_uid]
                if not path or path[-1] != nid:
                    if not path:
                        path.append(int(nid))
                if int(nhop) not in path:
                    path.append(int(nhop))

                if etype == "SELF_HEAL_REROUTE":
                    packet_had_reroute[p_uid] = True
                    reroute_decisions.append({
                        "time": t,
                        "packet_uid": p_uid,
                        "node_id": nid,
                        "failed_neighbor": ev.get("failed_neighbor"),
                        "new_next_hop": nhop,
                        "score": ev.get("score")
                    })

                observed_route_events.append({
                    "time": t,
                    "packet_uid": p_uid,
                    "event_type": etype,
                    "node_id": nid,
                    "next_hop": nhop,
                    "mode": ev.get("mode", "RECOVERY" if etype == "SELF_HEAL_REROUTE" else "NORMAL"),
                    "failed_neighbor": ev.get("failed_neighbor")
                })

    initial_observed: List[int] = []
    alternate_observed: List[int] = []
    current_observed: List[int] = []

    if packet_order:
        current_observed = list(packet_hops[packet_order[-1]])
        # Pick initial route from first packet before fault (or first packet overall)
        for uid in packet_order:
            pt = packet_first_time[uid]
            if first_fault_time is None or pt < first_fault_time:
                if len(packet_hops[uid]) >= 2:
                    initial_observed = list(packet_hops[uid])
                    break
        if not initial_observed:
            initial_observed = list(packet_hops[packet_order[0]])

        # Pick alternate route after fault/reroute that differs from initial route (or any post-reroute path)
        for uid in packet_order:
            pt = packet_first_time[uid]
            path = packet_hops[uid]
            is_post_fault = (first_fault_time is not None and pt >= first_fault_time) or packet_had_reroute.get(uid, False)
            if is_post_fault and len(path) >= 2:
                if path != initial_observed or packet_had_reroute.get(uid, False):
                    alternate_observed = list(path)
                    # Keep scanning briefly in case the very first rerouting packet only partially completed,
                    # prefer longest or last steady post-fault route that starts at same source
                    if initial_observed and path[0] == initial_observed[0] and len(path) >= len(initial_observed) - 1:
                        break

    return {
        "initial_observed_route": initial_observed,
        "alternate_observed_route": alternate_observed,
        "current_observed_route": current_observed,
        "reroute_decisions": reroute_decisions,
        "observed_route_events": observed_route_events
    }


# ---------------------------------------------------------------------------
# Runner Artifact Integration Function
# ---------------------------------------------------------------------------
def parse_and_save_run_artifacts(run_dir: str) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Reads simulation.log in the given run directory, parses all events and metrics,
    and writes out 'parsed_metrics.json' and 'trace_events.json' inside the directory.
    Never overwrites or deletes raw simulation.log.

    Returns:
        (success, message, parsed_results)
    """
    log_path = os.path.join(run_dir, "simulation.log")
    if not os.path.isfile(log_path):
        return False, f"simulation.log not found in directory: '{run_dir}'", {}

    parser = NS3LogParser()
    run_id = os.path.basename(run_dir)
    res = parser.parse(log_path, run_id=run_id)

    # Read run_config.json if available to persist complete Part E experiment metadata
    run_config_data: Dict[str, Any] = {}
    config_path = os.path.join(run_dir, "run_config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as fc:
                run_config_data = json.load(fc)
        except Exception:
            run_config_data = {}

    exp_meta = run_config_data.get("experiment", {})
    cfg_raw = run_config_data.get("config", {})
    obs_routes = res.get("observed_routes", {})

    # 1. Save parsed_metrics.json (flattened/compact metrics + Part E experiment record)
    metrics_path = os.path.join(run_dir, "parsed_metrics.json")
    compact_metrics = {
        "source_tx": res["metrics"]["source_tx"]["value"],
        "sink_rx": res["metrics"]["sink_rx"]["value"],
        "pdr": res["metrics"]["pdr"]["value"],
        "packet_loss": res["metrics"]["packet_loss"]["value"],
        "avg_latency_s": res["metrics"]["avg_latency"]["value"],
        "recovery_time_s": res["metrics"]["recovery_time"]["value"],
        "total_energy_j": res["metrics"]["total_energy_consumed"]["value"],
        "route_changes": res["metrics"]["route_changes"]["value"],
        "fault_detections": res["metrics"]["fault_detections"]["value"],
        "ack_timeouts": res["metrics"]["ack_timeouts"]["value"],
        "requested_packet_count": exp_meta.get("requested_packet_count") or cfg_raw.get("packet_count") or res.get("run_info", {}).get("packet_count_requested"),
        "actual_packet_count_generated": res["metrics"]["source_tx"]["value"],
        "packet_interval_s": exp_meta.get("packet_interval") or cfg_raw.get("packet_interval") or res.get("run_info", {}).get("packet_interval_s"),
        "source_node_id": exp_meta.get("source_node_id") or cfg_raw.get("source_node_id"),
        "sink_node_id": exp_meta.get("sink_node_id") or cfg_raw.get("sink_node_id"),
        "initial_route_mode": exp_meta.get("initial_route_mode") or cfg_raw.get("initial_route_mode", "auto"),
        "requested_manual_route": exp_meta.get("requested_manual_route") or cfg_raw.get("requested_initial_route"),
        "actual_observed_routes": obs_routes,
        "failure_conditions": exp_meta.get("failure_conditions", {}),
        "rl_learning_mode": exp_meta.get("rl_learning_mode"),
        "initial_qtable_provenance": exp_meta.get("initial_qtable_provenance"),
        "final_q_table": res.get("q_table", {}),
        "full_metrics": res["metrics"]
    }

    try:
        with open(metrics_path, "w", encoding="utf-8") as f:
            json.dump(compact_metrics, f, indent=2)
    except Exception as e:
        return False, f"Failed to save parsed_metrics.json: {str(e)}", res

    # 2. Save trace_events.json (full chronological event trace)
    trace_path = os.path.join(run_dir, "trace_events.json")
    trace_payload = {
        "run_id": run_id,
        "event_count": len(res["events"]),
        "rl_event_count": len(res["rl_events"]),
        "q_updates_count": len(res.get("q_updates", [])),
        "events": res["events"],
        "rl_events": res["rl_events"],
        "q_updates": res.get("q_updates", []),
        "cand_q_updates": res.get("cand_q_updates", []),
        "node_energy": res["node_energy"],
        "q_table": res["q_table"],
        "state_visits": res["state_visits"],
        "observed_routes": obs_routes
    }

    try:
        with open(trace_path, "w", encoding="utf-8") as f:
            json.dump(trace_payload, f, indent=2)
    except Exception as e:
        return False, f"Failed to save trace_events.json: {str(e)}", res

    msg = f"Parsed {len(res['events'])} events, {len(res.get('q_updates', []))} Q-updates, and {len(res['metrics'])} metrics into '{run_dir}'."
    return True, msg, res


# ---------------------------------------------------------------------------
# Q-Table Temporal Reconstruction Helper
# ---------------------------------------------------------------------------
def reconstruct_q_table_from_updates(
    initial_q_table: Any = None,
    q_updates: Optional[List[Dict[str, Any]]] = None,
    up_to_time: Optional[float] = None,
    node_id: Optional[int] = None,
    initial_table: Optional[Dict[int, Dict[str, float]]] = None
) -> Dict[int, Dict[str, float]]:
    """
    Reconstructs the 16-state x 3-action Q-table by chronologically applying
    authentic [Q-TABLE-UPDATE] events up to up_to_time.
    Optionally filters by node_id.
    Accepts either (q_updates, initial_table=...) or (initial_q_table, q_updates, ...).
    Never invents or fabricates missing values.
    """
    # Normalize argument order if q_updates was passed as first positional argument
    actual_updates = None
    actual_initial = None

    if isinstance(initial_q_table, list):
        actual_updates = initial_q_table
        actual_initial = initial_table or (q_updates if isinstance(q_updates, dict) else None)
    elif isinstance(initial_q_table, dict):
        actual_initial = initial_q_table
        actual_updates = q_updates
    else:
        actual_updates = q_updates
        actual_initial = initial_table

    # 1. Base table initialized to provided initial table or 0.0 for 16 states
    table: Dict[int, Dict[str, float]] = {}
    action_map = {0: "FWD", 1: "DEF", 2: "AVD"}

    for s in range(16):
        init_s = actual_initial.get(s, {}) if actual_initial else {}
        table[s] = {
            "FWD": float(init_s.get("FWD", 0.0)),
            "DEF": float(init_s.get("DEF", 0.0)),
            "AVD": float(init_s.get("AVD", 0.0))
        }

    if not actual_updates:
        return table

    # 2. Chronological application
    sorted_updates = sorted(actual_updates, key=lambda u: (u.get("time", 0.0), u.get("total_updates", 0)))
    for upd in sorted_updates:
        t = upd.get("time", 0.0)
        if up_to_time is not None and t > up_to_time:
            break
        if node_id is not None and upd.get("node_id") is not None and upd.get("node_id") != node_id:
            continue

        s = upd.get("state")
        a = upd.get("action")
        new_q = upd.get("new_q")
        if s is not None and a is not None and new_q is not None and 0 <= s < 16 and a in action_map:
            table[s][action_map[a]] = float(new_q)

    return table

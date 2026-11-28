"""
rl_state_decoder.py - Decodes authentic NS-3 Q-learning states and actions.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
Module: Step 7 RL State & Action Decoding

Implements the exact 16-state and action definitions from NS-3 C++:
src/aqua-sim-ng/model/aqua-sim-routing-vbf.cc lines 510-545.
Formula: state = (faultLevel * 8) + (energyLevel * 2) + progressLevel
"""

from typing import Dict, Any, Optional

# Actions defined in aqua-sim-routing-vbf.h
ACTION_NAMES = {
    0: "RL_FORWARD",
    1: "RL_DEFER",
    2: "RL_AVOID"
}

ACTION_DESCRIPTIONS = {
    0: "Forward packet toward selected forwarding candidate",
    1: "Defer transmission / hold packet in queue",
    2: "Drop packet locally (energy conservation / loop avoidance)"
}


def decode_16_state(state_id: int) -> Dict[str, Any]:
    """
    Decodes an integer state ID (0 to 15) using the verified NS-3 C++ formula:
    state = (faultLevel * 8) + (energyLevel * 2) + progressLevel

    Parameters:
        state_id: Integer state (0 to 15).

    Returns:
        Dictionary with decoded state components.
    """
    if not isinstance(state_id, int) or state_id < 0 or state_id > 15:
        return {
            "state_id": state_id,
            "is_valid": False,
            "fault_level": None,
            "fault_label": "Unknown",
            "energy_level": None,
            "energy_label": "Unknown",
            "progress_level": None,
            "progress_label": "Unknown",
            "summary": f"State {state_id} (Unrecognized 16-State ID)"
        }

    fault_level = state_id // 8
    rem = state_id % 8
    energy_level = rem // 2
    progress_level = rem % 2

    fault_label = "Suspect (Timeouts >= 2)" if fault_level == 1 else "Healthy (Timeouts < 2)"

    energy_labels = {
        0: "High Energy (> 75 J)",
        1: "Medium Energy (50 - 75 J)",
        2: "Low Energy (25 - 50 J)",
        3: "Critical Energy (<= 25 J)"
    }
    energy_label = energy_labels.get(energy_level, "Unknown")

    progress_label = "Positive Progress (> 0 m)" if progress_level == 1 else "Non-Positive Progress (<= 0 m)"

    summary = f"{'Suspect' if fault_level == 1 else 'Healthy'} | {energy_label.split(' ')[0]} | {'Advancing' if progress_level == 1 else 'No Progress'}"

    return {
        "state_id": state_id,
        "is_valid": True,
        "fault_level": fault_level,
        "fault_label": fault_label,
        "energy_level": energy_level,
        "energy_label": energy_label,
        "progress_level": progress_level,
        "progress_label": progress_label,
        "summary": summary
    }


def decode_action(action_id: int) -> Dict[str, Any]:
    """
    Decodes an integer RL action ID using the NS-3 C++ enum:
    0: RL_FORWARD, 1: RL_DEFER, 2: RL_AVOID
    """
    name = ACTION_NAMES.get(action_id, f"UNKNOWN_ACTION_{action_id}")
    desc = ACTION_DESCRIPTIONS.get(action_id, "Unrecognized action ID")
    return {
        "action_id": action_id,
        "name": name,
        "description": desc
    }


def describe_reward(reward: float, action: int = 0) -> str:
    """
    Provides an authentic interpretation of logged reward values based on NS-3 C++ logic.
    """
    if abs(reward - 20.0) < 1e-4:
        return "Terminal Surface Sink Delivery Bonus (+20.0)"
    elif abs(reward - (-8.0)) < 1e-4:
        return "Acoustic ACK Timeout Penalty (-8.0)"
    elif reward > 0.0:
        return f"Acoustic Progress & Forwarding Reward (+{reward:.2f})"
    elif reward < 0.0:
        return f"Energy Dissipation or Delay Penalty ({reward:.2f})"
    else:
        return "Neutral Feedback (0.0)"

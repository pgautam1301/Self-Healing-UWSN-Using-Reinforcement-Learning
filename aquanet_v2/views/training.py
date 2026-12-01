"""
training.py - "Training" tab: the place where you DO things with the agent.

  1. Train the agent   run several simulations (episodes) in a row; each starts from what the
                       previous one learned. Afterwards a short result is shown.
  2. Test              untrained vs trained agent on the same failure and seed, learning off.

After training it shows the learning charts and what the agent knows now.
"""

import random
import re
from datetime import datetime



import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from models.uwsn_graph import NetworkGraph, get_template_topology
from theme import render_header, render_alert
from utils.rl_learning import agent_info, reset_agent, network_changes
from utils.run_store import run_with_agent, list_runs, load_run, failure_summary, q_dict
from utils.rl_learning import route_summary
from views.results_common import explain_box, PLOT_LAYOUT
from views.history import _q_cards_html

LINE_COLORS = ["#C5D86D", "#E5A875", "#D96C63", "#8FBF9F", "#F1F0E8", "#B39DDB", "#7FB3A8", "#E8C547"]


def _failed_ids(failure_text) -> str:
    """'Node 25, Node 46 fail at 15s' or 'Node 25 at 15s, Node 23 at 20s' -> '25, 46'."""
    return ", ".join(re.findall(r"Node (\d+)", failure_text or "")) or "—"


def _learning_charts(session: str) -> None:
    """The chart that proves learning, for one training session."""
    eps = sorted([r for r in list_runs("training") if r.get("training_session") == session],
                 key=lambda r: r.get("episode") or 0)
    full = [f for f in (load_run(r["run_id"]) for r in eps) if f]
    if not eps:
        return
    varied = len({r.get("failure_text") for r in eps}) > 1
    xs = [r["episode"] for r in eps]
    xaxis = dict(title="Episode", dtick=1)
    if varied:   # show which sensor failed under each episode number
        xaxis = dict(title="Episode (sensor that failed)", tickvals=xs,
                     ticktext=[f"{r['episode']}<br>✗{_failed_ids(r.get('failure_text'))}"
                               for r in eps])
    # One chart: what the source learned about each neighbour, episode by episode.
    # (Delivery and timeouts per episode are in the episode table below it.)
    src = next((n["id"] for n in (full[0]["topology"]["nodes"] if full else []) if n.get("role") == "source"), None)
    if src is None:
        return
    fig = go.Figure()
    all_nbs = sorted({nb for f in full for nb in q_dict(f.get("q_after")).get(src, {})})

    def _series(nb):
        return [q_dict(f.get("q_after")).get(src, {}).get(nb) for f in full]

    # Only the neighbours that tell the story: the source's best choice in some episode, or a big change.
    best_ever = set()
    for f in full:
        row = q_dict(f.get("q_after")).get(src, {})
        if row:
            best_ever.add(max(row, key=row.get))

    def _swing(nb):
        vals = [v for v in _series(nb) if v is not None]
        return (max(vals) - min(vals)) if vals else 0.0

    failed_ever = {int(x) for f in full for x in (f.get("failed_nodes") or [])}
    nbs = [nb for nb in all_nbs if nb in best_ever or nb in failed_ever or _swing(nb) >= 5.0]
    nbs = sorted(nbs, key=lambda nb: (nb not in best_ever and nb not in failed_ever, -_swing(nb)))[:7]
    nbs = sorted(nbs) or all_nbs[:7]
    hidden = len(all_nbs) - len(nbs)
    for i, nb in enumerate(nbs):
        fig.add_scatter(x=[f["episode"] for f in full],
                        y=[q_dict(f.get("q_after")).get(src, {}).get(nb) for f in full],
                        mode="lines+markers", name=f"Q({src}→{nb})",
                        line=dict(color=LINE_COLORS[i % len(LINE_COLORS)], width=3))
    fig.update_layout(title=f"What the source (Node {src}) learned about each neighbour", height=360,
                      xaxis=xaxis, yaxis=dict(title="Q-value (higher = better)"), **PLOT_LAYOUT)
    st.plotly_chart(fig, use_container_width=True, theme=None, key=f"tr_q_{session}")
    shown = (f" Showing the {len(nbs)} neighbours that were the source's best choice, failed, or changed a lot; "
             f"{hidden} other neighbour{'s' if hidden != 1 else ''} with little change {'are' if hidden != 1 else 'is'} "
             "hidden." if hidden > 0 else "")
    if varied:
        st.caption("A different sensor failed in each episode (✗ under the episode number). A neighbour's Q drops "
                   "in the episodes where its route broke and recovers when it works again, so the agent learns "
                   "which neighbours are reliable overall." + shown)
    else:
        st.caption("The failed neighbour's Q goes down and the backup's Q goes up, so the source learns to prefer "
                   "the backup." + shown)


def _episode_story(full: dict) -> dict:
    """Routes the packets took in one training episode, and what broke."""
    topo = full.get("topology", {})
    sink = next((n["id"] for n in topo.get("nodes", []) if n.get("role") == "sink"), None)
    failed = [int(x) for x in (full.get("failed_nodes") or [])]
    ftime = full.get("failure_time") if failed else None
    rs = route_summary(full.get("selections", []), sink, ftime, failed)
    before, after = rs.get("before") or [], rs.get("after") or []
    if failed and not before:          # nothing completed before the failure: show the route after it
        before, after = after, []
    return {"episode": full.get("episode"), "failed": failed, "ftime": ftime, "before": before,
            "after": after if after != before else [], "rx": full.get("rx"), "tx": full.get("tx"),
            "topology": topo}


_CHIP = ("display:inline-block;min-width:30px;text-align:center;padding:1px 7px;border-radius:6px;"
         "font-size:0.82rem;margin:2px 0;font-variant-numeric:tabular-nums;")


def _chips(route, red=(), green=()):
    out = []
    for n in route:
        if n in red:
            st_ = "background:#5A2E2B;color:#F3B1AA;text-decoration:line-through;"
        elif n in green:
            st_ = "background:#3E5E3C;color:#C5D86D;font-weight:700;"
        else:
            st_ = "background:#284438;color:#F1F0E8;"
        out.append(f"<span style='{_CHIP}{st_}'>{n}</span>")
    return "<span style='color:#7F948A;margin:0 3px;'>→</span>".join(out) or "<span style='color:#7F948A;'>—</span>"


def _route_cards(stories: list) -> list:
    """One HTML card per episode (returned as a list, so each card can get its own network picture)."""
    lbl = "display:inline-block;width:56px;font-size:0.8rem;color:#AAB9AA;"
    cards, seen_on_route = [], set()
    for st_ in stories:
        failed, before, after = st_["failed"], st_["before"], st_["after"]
        hit = [n for n in failed if n in before]
        head = (f"<span style='color:#D96C63;'>✗ {', '.join(map(str, failed))} at {st_['ftime']:.0f} s</span>"
                if failed else "<span style='color:#AAB9AA;'>no failure</span>")
        body = ""
        if hit and after:
            fresh = [n for n in after if n not in before]
            body = (f"<div><span style='{lbl}'>before</span>{_chips(before, red=hit)}"
                    f"<span style='display:inline-block;width:22px;'></span>"
                    f"<span style='{lbl}'>after</span>{_chips(after, green=fresh)}</div>")
        else:
            body = f"<div><span style='{lbl}'>route</span>{_chips(before, red=hit)}</div>"
            if not failed:
                note = "No failure in this episode."
            elif hit:
                note = "The route broke and no complete new path was recorded before the episode ended."
            elif any(n in seen_on_route for n in failed):
                note = f"<span style='color:#C5D86D;'>✓ avoided {', '.join(map(str, failed))} (learned)</span>"
            else:
                note = f"{', '.join(map(str, failed))} not on the route — packets not affected"
            body = body.replace("</div>", f"<span style='font-size:0.8rem;color:#AAB9AA;margin-left:14px;'>{note}</span></div>", 1)
        seen_on_route |= set(hit)
        cards.append(
            "<div style='background:#1E352C;border:1px solid #3B5A4B;border-radius:10px;padding:7px 12px;margin-bottom:2px;'>"
            "<div style='display:flex;justify-content:space-between;font-size:0.88rem;margin-bottom:4px;'>"
            f"<span><b style='color:#F1F0E8;'>Ep {st_['episode']}</b> &nbsp;{head}</span>"
            f"<span style='color:#AAB9AA;'>{st_['rx']}/{st_['tx']} delivered</span></div>{body}</div>")
    return cards


def _network_picture(story: dict, fail_label: str = "✗ failed") -> str:
    """Whole network faint; failed sensors red; route before dashed grey; route after green."""
    nodes = story["topology"].get("nodes", [])
    if not nodes:
        return ""
    pos = {int(n["id"]): (float(n["x"]), float(n["y"])) for n in nodes}
    role = {int(n["id"]): n.get("role") for n in nodes}
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    pad = 40
    vb = f"{min(xs) - pad} {min(ys) - pad - 20} {max(xs) - min(xs) + 2 * pad} {max(ys) - min(ys) + 2 * pad + 20}"
    big = len(nodes) > 40
    r_node = 9 if big else 15
    parts = []
    if not big:    # faint links (skipped on big networks: too many lines)
        for l in story["topology"].get("links", []):
            if l.get("status") == "Too far":
                continue
            a, b = pos.get(int(l["source_id"])), pos.get(int(l["target_id"]))
            if a and b:
                parts.append(f"<line x1='{a[0]}' y1='{a[1]}' x2='{b[0]}' y2='{b[1]}' stroke='#2E473B' stroke-width='1.2'/>")

    def seg(route, style):
        out = []
        for u, v in zip(route, route[1:]):
            if u in pos and v in pos:
                out.append(f"<line x1='{pos[u][0]}' y1='{pos[u][1]}' x2='{pos[v][0]}' y2='{pos[v][1]}' {style}/>")
        return "".join(out)

    before, after, failed = story["before"], story["after"], set(story["failed"])
    if after:
        parts.append(seg(before, "stroke='#AAB9AA' stroke-width='3' stroke-dasharray='8 6'"))
        parts.append(seg(after, "stroke='#C5D86D' stroke-width='5' stroke-opacity='0.9'"))
    else:
        parts.append(seg(before, "stroke='#C5D86D' stroke-width='5' stroke-opacity='0.9'"))
    used = set(after or before)
    for nid, (x, y) in pos.items():
        if nid in failed:
            fill, txt = "#D96C63", "#172923"
        elif role[nid] == "source":
            fill, txt = "#C5D86D", "#172923"
        elif role[nid] == "sink":
            fill, txt = "#E5A875", "#172923"
        elif nid in used:
            fill, txt = "#8FBF6A", "#172923"
        else:
            fill, txt = "#284438", "#AAB9AA"
        parts.append(f"<circle cx='{x}' cy='{y}' r='{r_node}' fill='{fill}' stroke='#3B5A4B'/>")
        parts.append(f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-size='{9 if big else 11}' "
                     f"font-weight='700' fill='{txt}'>{nid}</text>")
        if nid in failed:
            parts.append(f"<text x='{x}' y='{y - r_node - 6}' text-anchor='middle' font-size='12' fill='#D96C63'>{fail_label}</text>")
    legend = ("<div style='display:flex;gap:18px;flex-wrap:wrap;font-size:12px;color:#AAB9AA;margin-top:6px;'>"
              "<span><svg width='28' height='8'><line x1='0' y1='4' x2='28' y2='4' stroke='#AAB9AA' stroke-width='2.5' stroke-dasharray='6 4'/></svg> route before the failure</span>"
              "<span><svg width='28' height='8'><line x1='0' y1='4' x2='28' y2='4' stroke='#C5D86D' stroke-width='4'/></svg> route after (or the route, if nothing broke)</span>"
              "<span style='color:#D96C63;'>● failed sensor</span><span style='color:#C5D86D;'>● source</span>"
              "<span style='color:#E5A875;'>● sink</span></div>")
    return ("<div style='font-family:sans-serif;background:#172923;'>"
            f"<svg viewBox='{vb}' preserveAspectRatio='xMidYMid meet' "
            "style='width:100%;height:360px;background:#1C332B;border:1px solid #3B5A4B;border-radius:12px;'>"
            + "".join(parts) + "</svg>" + legend + "</div>")


def _first_hop_choices(rec, before_fail: bool):
    src = None
    for n in rec["topology"]["nodes"]:
        if n.get("role") == "source":
            src = n["id"]
    t_fail = rec.get("failure_time", 1e9) if rec.get("failed_nodes") else 1e9
    counts = {}
    for s in rec.get("selections", []):
        if s["node"] == src and ((s["time"] < t_fail) == before_fail):
            counts[s["selected"]] = counts.get(s["selected"], 0) + 1
    return ", ".join(f"Node {k}: {v}×" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])) or "—"


def _failure_candidates(graph: NetworkGraph) -> list:
    """Sensors that may fail in a 'vary the failure' episode: not the source or sink, and the
    source can still reach the sink without them (otherwise there is nothing to learn)."""
    relays = sorted(nid for nid, n in graph.nodes.items() if n.role not in ("source", "sink"))
    srcs, snks = graph.get_source_nodes(), graph.get_sink_nodes()
    if not srcs or not snks:
        return relays
    g = NetworkGraph.from_dict(graph.to_dict())
    g.sync_links_with_range()
    for n in g.nodes.values():
        if n.status == "Failed":
            n.status = "Operational"
    ok = [nid for nid in relays if g.find_path(srcs[0].id, snks[0].id, excluded_nodes={nid})]
    return ok or relays


def _episode_graph(graph: NetworkGraph, node_ids, fail_time: float) -> NetworkGraph:
    """A copy of the network where only `node_ids` (one id or a list) fail at `fail_time`.
    The user's network is not changed."""
    ids = [int(x) for x in (node_ids if isinstance(node_ids, (list, tuple, set)) else [node_ids])]
    g = NetworkGraph.from_dict(graph.to_dict())
    for n in g.nodes.values():
        if n.status == "Failed":
            n.status = "Operational"
        n.failure_time = None
    g.failure_config.failed_nodes = ids
    g.failure_config.failed_links = []
    g.failure_config.failure_time = float(fail_time)
    for nid in ids:
        g.nodes[nid].status = "Failed"
    return g


def _clean_copy(graph: NetworkGraph) -> NetworkGraph:
    g = NetworkGraph.from_dict(graph.to_dict())
    g.sync_links_with_range()
    for n in g.nodes.values():
        if n.status == "Failed":
            n.status = "Operational"
        n.failure_time = None
    g.failure_config.failed_nodes = []
    g.failure_config.failed_links = []
    return g


def _route_of(rec: dict) -> list:
    """The route the packets took at the END of a run: the detour if the run had a failure, else the normal route."""
    if not rec:
        return []
    sink = next((n["id"] for n in rec.get("topology", {}).get("nodes", []) if n.get("role") == "sink"), None)
    r = route_summary(rec.get("selections", []), sink,
                      rec.get("failure_time") if rec.get("failed_nodes") else None, rec.get("failed_nodes"))
    return r.get("after") or r.get("before") or []


def _current_route(graph: NetworkGraph) -> tuple:
    """(route, where it comes from): the last run on this network if there is one, else the estimated route."""
    runs = [r for r in list_runs() if r.get("topology_name") == graph.name]   # newest first
    for r in runs:
        route = _route_of(load_run(r["run_id"]))
        if len(route) >= 2:
            return route, f"the route in your last run on this network ({r['run_id']})"
    est = _clean_copy(graph).compute_simulation_routing().get("primary_path") or []
    return est, "the estimated route (no run on this network yet)"


def _relays_on_route(graph: NetworkGraph, route: list, k: int = 1) -> list:
    """Up to k relays on the route, taken from the middle outwards, such that the source can still reach the
    sink without ALL of them (so there is always something to heal). Empty list if none qualifies."""
    relays = [n for n in route[1:-1] if n in graph.nodes and graph.nodes[n].role not in ("source", "sink")]
    if not relays:
        return []
    g = _clean_copy(graph)
    src, snk = route[0], route[-1]
    mid = (len(relays) - 1) / 2.0
    chosen = []
    for nid in sorted(relays, key=lambda r: abs(relays.index(r) - mid)):
        if len(chosen) >= k:
            break
        if g.find_path(src, snk, excluded_nodes=set(chosen) | {nid}):
            chosen.append(nid)
    return chosen


def _still_connected(graph: NetworkGraph, failed: list) -> bool:
    srcs, snks = graph.get_source_nodes(), graph.get_sink_nodes()
    if not srcs or not snks:
        return False
    return bool(_clean_copy(graph).find_path(srcs[0].id, snks[0].id, excluded_nodes=set(failed)))


def _change_text(diff: dict) -> str:
    parts = []
    if diff["nodes_added"]:
        parts.append("sensors added: " + ", ".join(map(str, diff["nodes_added"])))
    if diff["nodes_removed"]:
        parts.append("sensors removed: " + ", ".join(map(str, diff["nodes_removed"])))
    if diff["links_added"]:
        parts.append("new links: " + ", ".join(l.replace("-", "↔") for l in diff["links_added"]))
    if diff["links_removed"]:
        parts.append("lost links: " + ", ".join(l.replace("-", "↔") for l in diff["links_removed"]))
    return "; ".join(parts)


def render_training_view() -> None:
    render_header(
        "Training the RL Agent",
        "Each simulation is one training episode. The agent keeps its Q-tables between episodes, so it gets better over time.",
    )
    if "network_graph" not in st.session_state:
        st.session_state.network_graph = get_template_topology("6-Node Verified Self-Healing")
    graph: NetworkGraph = st.session_state.network_graph

    explain_box(
        "<strong>How the agent learns (Q-learning):</strong> every node keeps a small table "
        "<em>Q(node → neighbour)</em>. After each packet it updates one value:<br>"
        "&nbsp;&nbsp;<code>new Q = old Q + α × (reward + γ × neighbour's best Q − old Q)</code> &nbsp; with α = 0.3, γ = 0.9<br>"
        "Rewards: <strong>+5 to +10</strong> neighbour confirmed (more progress towards the sink = more reward), "
        "<strong>+20</strong> delivered to the sink, <strong>−20</strong> no reply (timeout).<br>"
        "While training, 10% of decisions try a random neighbour (exploration) so the agent can discover better paths."
    )

    # What the agent knows now (before / after you train)
    agent = agent_info(graph.name)
    changes = network_changes(graph) if agent["exists"] else None
    if changes:
        render_alert(
            "<strong>The network changed since the agent last learned on it</strong> ("
            + _change_text(changes) + "). The old Q-values are still used and new links start at 0. "
            "After a big change, tick <strong>Start from scratch</strong> below for a clean start.",
            alert_type="warning",
        )
    if agent["exists"]:
        last = st.session_state.get("training_last")
        before_q = q_dict(last.get("before_q")) if (last and last.get("network") == graph.name) else {}
        with st.expander(f"What the agent knows now — {agent['runs_trained']} episodes learned "
                         f"(Q-values of all {len(agent['table'])} nodes)", expanded=False):
            st.caption(f"Last updated {agent['last_updated'] or '—'} · Q(node → next hop), ★ = each sensor's "
                       "best next hop" + (" · ▲/▼ = change from the last training" if before_q else ""))
            st.markdown(_q_cards_html(agent["table"], before_q, set(graph.failure_config.failed_nodes)),
                        unsafe_allow_html=True)
    else:
        st.caption("The agent has not learned anything on this network yet: every Q-value is 0, "
                   "so only the rules decide.")

    # ---------------- 1. Train ----------------
    st.markdown("### 1. Train the agent")
    MODE_SAME, MODE_ROUTE, MODE_PICK = ("Same failure every episode", "Break the route in each episode",
                                        "Pick sensors (taking turns)")
    t1, t2, t3, t4, t5 = st.columns([1, 1, 1.5, 1, 1])
    episodes = t1.slider("Episodes", 2, 15, 5)
    packets = t2.slider("Packets per episode", 20, 100, 40, step=10)
    mode = t3.selectbox("Failure in each episode", [MODE_SAME, MODE_ROUTE, MODE_PICK], key="train_fail_mode")
    t4.markdown("<div style='height:1.9rem'></div>", unsafe_allow_html=True)
    fresh = t4.checkbox("Start from scratch", value=bool(changes), help="Forget the old agent first.")
    t5.markdown("<div style='height:1.6rem'></div>", unsafe_allow_html=True)
    go_train = t5.button("🎓 Train agent", type="primary", use_container_width=True, key="btn_train_agent")
    picks = []
    route0, route_src = [], ""
    if mode == MODE_SAME:
        st.caption(f"Every episode uses the failure set in Build Network: **{failure_summary(graph)}**.")
    elif mode == MODE_ROUTE:
        route0, route_src = _current_route(graph)
        n_relays = max(1, len([n for n in route0[1:-1] if n in graph.nodes]))
        per_ep = int(st.number_input(
            f"Sensors to break per episode (1–{n_relays}, the relays on the current route)", min_value=1,
            max_value=n_relays, value=min(int(st.session_state.get("train_route_k_last", 1)), n_relays), step=1,
            key="train_route_k_n",
            help="Taken from the middle of the route outwards. Only sensors whose loss still leaves some path to "
                 "the sink are chosen, so fewer may fail than you ask for."))
        st.session_state.train_route_k_last = per_ep
        first = _relays_on_route(graph, route0, per_ep)
        if not first:
            st.warning("The current route has no relay that can fail and still leave a path to the sink, "
                       "so episodes will run without a failure. Try a network with more sensors.")
        else:
            few = (f" (you asked for {per_ep}, but only {len(first)} can fail together and still leave a path)"
                   if len(first) < per_ep else "")
            what = ("1 relay from the middle of the route fails" if per_ep == 1
                    else f"{per_ep} relays from the middle of the route fail together")
            st.caption(f"Each episode breaks the route the agent is using: {what} at a random time. Episode 1 fails "
                       f"**sensor{'s' if len(first) > 1 else ''} {', '.join(map(str, first))}**{few} on {route_src}: "
                       f"{' → '.join(map(str, route0))}. Each next episode breaks the detour the agent found in "
                       "the episode before. Your failure setting in Build Network is not changed.")
    else:
        # Show the route the packets use now, so the user picks sensors that matter
        route_now, route_from = _current_route(graph)
        route_relays = [n for n in route_now[1:-1] if n in graph.nodes and graph.nodes[n].role not in ("source", "sink")]
        cur_picks = list(st.session_state.get("train_fail_picks") or [])
        chip_html = []
        for n in route_now:
            if n in cur_picks:
                sty = "background:#5A2E2B;color:#F3B1AA;text-decoration:line-through;"
            elif n in route_relays:
                sty = "background:#3E5E3C;color:#C5D86D;font-weight:700;"
            else:
                sty = "background:#284438;color:#F1F0E8;"
            chip_html.append(f"<span style='{_CHIP}{sty}'>{n}</span>")
        st.markdown(
            f"<div style='font-size:0.88rem;color:#F1F0E8;margin-bottom:2px;'>Route the packets use now "
            f"<span style='color:#AAB9AA;'>— {route_from}</span></div><div style='margin-bottom:6px;'>"
            + ("<span style='color:#7F948A;margin:0 3px;'>→</span>".join(chip_html) or "<span style='color:#AAB9AA;'>—</span>")
            + "</div>", unsafe_allow_html=True)

        others = sorted(nid for nid, n in graph.nodes.items()
                        if n.role not in ("source", "sink") and nid not in route_relays)
        options = route_relays + others            # route sensors first

        def _use_route():
            st.session_state.train_fail_picks = list(route_relays)

        def _clear():
            st.session_state.train_fail_picks = []

        b1, b2, _b3 = st.columns([1.3, 0.6, 3])
        b1.button("Pick the route's relays", on_click=_use_route, use_container_width=True,
                  key="btn_pick_route_relays", disabled=not route_relays)
        b2.button("Clear", on_click=_clear, use_container_width=True, key="btn_pick_clear")
        picks = st.multiselect("Sensors to fail", options, key="train_fail_picks",
                               format_func=lambda n: f"{n} — on the route" if n in route_relays else str(n))
        together = st.toggle("Fail them all together", key="train_fail_together",
                             help="Off: one picked sensor per episode, taking turns. "
                                  "On: every picked sensor fails in every episode, at the same moment.")
        off = [n for n in picks if n not in route_relays]
        if off:
            st.warning(f"Sensor{'s' if len(off) > 1 else ''} {', '.join(map(str, off))} "
                       f"{'are' if len(off) > 1 else 'is'} not on the route the packets use now, so failing "
                       f"{'them' if len(off) > 1 else 'it'} won't affect them — unless an earlier failure in this "
                       f"training moves the route through {'them' if len(off) > 1 else 'it'}.")
        with st.expander("Show the current route on the network", expanded=False):
            components.html(_network_picture({"before": route_now, "after": [], "failed": list(picks),
                                              "topology": graph.to_dict()}, fail_label="✗ picked"), height=410)
        if not picks:
            st.caption("Choose one or more sensors, or press \"Pick the route's relays\". "
                       "With none picked, episodes run without a failure.")
        elif together:
            st.caption("Every episode: sensors **" + ", ".join(map(str, picks)) + "** fail together at a random "
                       "time. Your failure setting in Build Network is not changed.")
            if not _still_connected(graph, picks):
                st.warning("Without all of these sensors the source cannot reach the sink at all, so the episodes "
                           "lose packets and have nothing to heal. Pick fewer sensors, or ones off the same path.")
        else:
            st.caption("Order: " + " → ".join(f"sensor {p}" for p in picks)
                       + (" → then again from the start." if episodes > len(picks) else ".")
                       + " One per episode, at a random time. Your failure setting in Build Network is not changed.")
            safe = set(_failure_candidates(graph))
            cut = [p for p in picks if p not in safe]
            if cut:
                st.warning(f"Without sensor{'s' if len(cut) > 1 else ''} {', '.join(map(str, cut))} the source "
                           "cannot reach the sink at all, so those episodes lose packets and have nothing to heal.")

    if st.session_state.get("training_error"):
        render_alert(st.session_state.pop("training_error"), alert_type="error")

    if go_train:
        if fresh:
            reset_agent(graph.name)
        before_info = agent_info(graph.name)
        before_count = before_info["runs_trained"]
        before_q = {str(n): {str(nb): q for nb, q in v.items()} for n, v in before_info["table"].items()}
        now = datetime.now()
        session = "train_" + now.strftime("%Y%m%d_%H%M%S")
        seed_base = int(now.timestamp()) % 9000   # new random situations in every session
        bar = st.progress(0.0, text="Starting training...")
        done = 0
        rng = random.Random(seed_base)
        route = list(route0)
        for ep in range(1, episodes + 1):
            ep_graph = graph
            label = ""
            fail_nodes = []
            if mode == MODE_ROUTE:
                fail_nodes = _relays_on_route(graph, route, int(st.session_state.get("train_route_k_n", 1)))
            elif mode == MODE_PICK and picks:
                fail_nodes = list(picks) if st.session_state.get("train_fail_together") else [picks[(ep - 1) % len(picks)]]
            if fail_nodes:
                fail_time = max(5, round(rng.uniform(0.2, 0.6) * packets))
                ep_graph = _episode_graph(graph, fail_nodes, fail_time)
                label = (f" (sensor{'s' if len(fail_nodes) > 1 else ''} {', '.join(map(str, fail_nodes))} "
                         f"fail{'s' if len(fail_nodes) == 1 else ''} at {fail_time}s)")
            elif mode != MODE_SAME:
                ep_graph = _clean_copy(graph)           # nothing to break this episode
                label = " (no failure)"
            bar.progress((ep - 1) / episodes, text=f"Episode {ep}/{episodes} running in NS-3{label}...")
            rec = run_with_agent(ep_graph, packet_count=packets, packet_interval=1.0, seed=seed_base + ep,
                                 use_trained_agent=True, learn=True, kind="training",
                                 training_session=session, episode=ep)
            if not rec.get("success"):
                st.session_state.training_error = f"Episode {ep} failed: {rec.get('message')}"
                break
            done += 1
            if mode == MODE_ROUTE:
                route = _route_of(load_run(rec["run_id"])) or route   # next episode breaks the detour found here
        bar.progress(1.0, text=f"Training finished: {done} episodes.")
        if mode == MODE_SAME:
            used = failure_summary(graph)
        elif mode == MODE_ROUTE:
            k = int(st.session_state.get("train_route_k_n", 1))
            used = f"break the route — {k} relay{'s' if k > 1 else ''} per episode, at a random time"
        elif picks:
            used = ("sensors " + ", ".join(map(str, picks)) + " together, at a random time"
                    if st.session_state.get("train_fail_together")
                    else "sensors " + " → ".join(map(str, picks)) + " taking turns, at a random time")
        else:
            used = "no failure"
        if done:
            st.session_state.training_last = {
                "failure_used": used,
                "session": session, "network": graph.name, "done": done, "fresh": fresh, "vary": mode != MODE_SAME,
                "before": before_count, "after": agent_info(graph.name)["runs_trained"], "before_q": before_q,
            }
        st.session_state.training_selected_session = session
        st.rerun()

    # Result of the training that just finished
    last = st.session_state.get("training_last")
    if last and last.get("network") == graph.name:
        render_alert(
            f"<strong>Last training: {last['done']} episodes</strong> — agent updated "
            f"{last['before']} → <strong>{last['after']}</strong> episodes"
            + (" (started from scratch)" if last["fresh"] else "")
            + f" &nbsp;·&nbsp; Failure used: {last.get('failure_used', '—')}",
            alert_type="success",
        )
        eps = sorted([r for r in list_runs("training") if r.get("training_session") == last["session"]],
                     key=lambda r: r.get("episode") or 0)
        stories = [_episode_story(f) for f in (load_run(r["run_id"]) for r in eps) if f]
        if stories:
            st.markdown("#### Routes in each episode")
            st.caption("Red = sensor that failed. Green = sensors on the new path the network found. "
                       "Switch on \"view on network\" to see an episode on the network, right under its row.")
            for story, card in zip(stories, _route_cards(stories)):
                c_card, c_view = st.columns([6, 1])
                c_card.markdown(card, unsafe_allow_html=True)
                c_view.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)
                if c_view.toggle("view on network", key=f"tr_view_{last['session']}_{story['episode']}"):
                    components.html(_network_picture(story), height=410)
        src_id = next((n["id"] for n in (stories[0]["topology"].get("nodes", []) if stories else [])
                       if n.get("role") == "source"), "source")
        with st.expander(f"What Node {src_id} learned — Q-values per episode", expanded=False):
            _learning_charts(last["session"])
        if eps:
            with st.expander("Episode table", expanded=False):
                def _routes_txt(run_id):
                    full = load_run(run_id) or {}
                    sink = next((n["id"] for n in full.get("topology", {}).get("nodes", [])
                                 if n.get("role") == "sink"), None)
                    rs = route_summary(full.get("selections", []), sink,
                                       full.get("failure_time") if full.get("failed_nodes") else None,
                                       full.get("failed_nodes"))
                    b4, af = rs.get("before") or [], rs.get("after") or []
                    txt = " → ".join(map(str, b4)) or "—"
                    if af and af != b4:
                        txt += "   then   " + " → ".join(map(str, af))
                    return txt
                st.dataframe(pd.DataFrame([{
                    "Episode": r["episode"], "Run": r["run_id"], "Failure": r.get("failure_text", "—"),
                    "Route used (before, then after the failure)": _routes_txt(r["run_id"]),
                    "Delivered": f"{r['rx']}/{r['tx']}",
                    "PDR (%)": r["pdr"], "ACK timeouts": r["ack_timeouts"],
                    "Recovery (s)": f"{r['recovery_time']:.2f}" if r["recovery_time"] is not None else "—",
                } for r in eps]), use_container_width=True, hide_index=True)

    # ---------------- 2. Test: untrained vs trained ----------------
    st.markdown("### 2. Test: untrained vs trained agent")
    st.caption(
        "Runs the same network, same failure and same random seed twice with learning switched OFF: "
        "once with an empty agent (only the heuristic rules decide) and once with the trained agent."
    )
    if not graph.failure_config.failed_nodes:
        st.warning("No failure is set for this network, so both agents will just use the normal route. "
                   "Set a node to fail in **Build Network → Fault Injection** to see the self-healing difference.")
    if st.button("🧪 Run the comparison test", disabled=not agent_info(graph.name)["exists"]):
        res = {}
        with st.spinner("Running untrained agent..."):
            res["untrained"] = run_with_agent(graph, packet_count=50, seed=7, use_trained_agent=False, learn=False, kind="evaluation")
        with st.spinner("Running trained agent..."):
            res["trained"] = run_with_agent(graph, packet_count=50, seed=7, use_trained_agent=True, learn=False, kind="evaluation")
        if all(r.get("success") for r in res.values()):
            st.session_state.training_eval = {k: v["run_id"] for k, v in res.items()}
        else:
            render_alert("Comparison failed: " + "; ".join(str(r.get("message")) for r in res.values() if not r.get("success")), alert_type="error")
    if not agent_info(graph.name)["exists"]:
        st.caption("Train the agent first to enable this test.")

    ev = st.session_state.get("training_eval")
    if ev:
        u, t = load_run(ev["untrained"]), load_run(ev["trained"])
        if u and t and u.get("topology_name") == graph.name:
            has_fail = bool(u.get("failed_nodes"))
            comp = pd.DataFrame([
                {"Measure": "Packets delivered", "Untrained (rules only)": f"{u['rx']}/{u['tx']}", "Trained (rules + learned Q)": f"{t['rx']}/{t['tx']}"},
                {"Measure": "Delivery ratio (PDR)", "Untrained (rules only)": f"{u['pdr']:.1f}%", "Trained (rules + learned Q)": f"{t['pdr']:.1f}%"},
                {"Measure": "ACK timeouts (lost hops)", "Untrained (rules only)": u["ack_timeouts"], "Trained (rules + learned Q)": t["ack_timeouts"]},
                {"Measure": "Recovery time", "Untrained (rules only)": f"{u['recovery_time']:.2f}s" if u["recovery_time"] is not None else "no reroute needed",
                 "Trained (rules + learned Q)": f"{t['recovery_time']:.2f}s" if t["recovery_time"] is not None else "no reroute needed"},
                {"Measure": "Energy used", "Untrained (rules only)": f"{u['total_energy']:.1f} J", "Trained (rules + learned Q)": f"{t['total_energy']:.1f} J"},
                {"Measure": "Source's next hop BEFORE failure" if has_fail else "Source's next hop", "Untrained (rules only)": _first_hop_choices(u, True), "Trained (rules + learned Q)": _first_hop_choices(t, True)},
            ] + ([
                {"Measure": "Source's next hop AFTER failure", "Untrained (rules only)": _first_hop_choices(u, False), "Trained (rules + learned Q)": _first_hop_choices(t, False)},
            ] if has_fail else []))
            st.dataframe(comp, use_container_width=True, hide_index=True)
            if has_fail:
                explain_box(
                    "<strong>How to read this:</strong> the untrained agent only knows the rules, so it keeps using the shortest "
                    "route until the node actually fails and packets time out. The trained agent remembers from training which "
                    "neighbour was unreliable and which led to the sink, so it can choose the better path earlier."
                )
            st.caption("Note: a few ACK timeouts can happen even without failures - two acoustic packets can collide. "
                       "That is why a node needs 2 timeouts in a row before it marks a neighbour as failed.")

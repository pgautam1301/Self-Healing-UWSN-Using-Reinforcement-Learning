# AquaNet V2 — Self-Healing Underwater Wireless Sensor Network Studio

**AquaNet V2** is an independent, modern web application for designing, simulating, and evaluating self-healing underwater wireless sensor networks (UWSNs) powered by reinforcement learning and acoustic channel dynamics.

> **Zero Impact on Existing System:**  
> This application is completely standalone and located strictly in `aquanet_v2/`. It does not modify `dashboard/app.py`, any existing simulation logic, or historical research datasets.

---

## Design System & Theme: Deep Forest & Dark Moss (NO BLUE)

AquaNet V2 uses a scientific, nature-inspired palette:

| Element | Color Hex | Role |
| :--- | :--- | :--- |
| **Deep Forest** | `#172923` | Global background |
| **Dark Moss** | `#284438` | Structural panels & cards |
| **Muted Green** | `#718B68` | Acoustic sensors & nominal links |
| **Lime Accent** | `#C5D86D` | Active controls, primary routes, source nodes |
| **Warm Sand** | `#E5A875` | Surface sink gateways, self-healing detour routes |
| **Off White** | `#F1F0E8` | High-contrast typography & headings |
| **Muted Text** | `#AAB9AA` | Metric subtitles & secondary text |
| **Failure Red** | `#D96C63` | Scheduled node faults, broken links, timeouts |

---

## How the self-healing RL works (simple version)

1. **Every node keeps a small Q-table**: one number per neighbour, `Q(node → neighbour)` = how good it is to send through that neighbour.
2. **Choosing the next hop**: `score = 0.6 × heuristic rules + 0.4 × learned Q`.
   The heuristic rules look at progress towards the sink, neighbour battery, link quality, distance and whether the neighbour lies on the straight line (VBF pipe) to the sink.
3. **Learning (Q-learning)** after every packet:
   `new Q = old Q + 0.3 × (reward + 0.9 × neighbour's best Q − old Q)`
   Rewards: **+5..+10** neighbour replied with an ACK (more progress = more reward), **+20** packet delivered to the sink, **−20** no reply (timeout).
4. **Self-healing**: after 2 timeouts in a row the neighbour is marked failed and skipped; the packet is resent through the next-best neighbour.
5. **Training**: the Q-tables of all nodes are saved after a run (`trained_agent/agent_<network>.txt`) and loaded at the start of the next run, so the agent improves run after run. While training, 10% of decisions try a random neighbour (exploration).

The C++ code is in `src/aqua-sim-ng/model/aqua-sim-routing-vbf.cc` (search for `NBQ-UPDATE`, `GetBestNeighborQ`, `rlTotalScore`).

---

## The 6 Tabs

1. **Overview** – the problem (acoustic channel, node failures) and the idea.
2. **Build Network** – drag nodes, set energy/range, and choose which node fails and when (Fault Injection).
3. **Simulation** – runs the real NS-3 simulation. Shows the packet replay with the **live Q-table of every node**, then **before vs after** tables: Q-values, energy per node, route before/after the failure, PDR, recovery time, timeouts. You can start from the trained or an untrained agent and choose whether the run should update the agent.
4. **Training** – runs several episodes in a row (each starts from what the previous one learned). Shows the source's Q-values per episode and an **untrained vs trained** test with the same failure and seed.
5. **Compare** – runs our RL routing against Rules only, DBR and EEDBR on the same network and failure, with one packets-delivered chart, a numbers table and a "Why Q-learning" table. 
6. **Records** – read-only history: totals of all saved runs, one row per trained agent (episodes learned, last trained, file), and every run with its route, delivery, Q-values before vs after and replay.

Saved data: `run_history/index.json` (list of runs) and each run's folder in `results_p10_recovery/dashboard_runs/` (`simulation.log`, `agent_before.txt`, `agent_after.txt`, `aquanet_run.json`).
The older views (`views/simulation.py`, `views/tested_results.py`) are kept in the code but no longer in the menu.

---

## How to Launch AquaNet V2

Open a terminal or PowerShell prompt and run:

```powershell
cd C:\Users\Gautam\Documents\UWSN\ns-3.41\aquanet_v2
..\dashboard\venv_windows\Scripts\python.exe -m streamlit run app.py --server.port 8502
```

### Running Both Dashboards Simultaneously
- **Original AquaNet Dashboard:** Runs on port `8501`:
  ```powershell
  cd C:\Users\Gautam\Documents\UWSN\ns-3.41\dashboard
  .\venv_windows\Scripts\python.exe -m streamlit run app.py --server.port 8501
  ```
- **New AquaNet V2 Studio:** Runs on port `8502`:
  ```powershell
  cd C:\Users\Gautam\Documents\UWSN\ns-3.41\aquanet_v2
  ..\dashboard\venv_windows\Scripts\python.exe -m streamlit run app.py --server.port 8502
  ```

---

## Architecture & File Structure

```
aquanet_v2/
├── app.py                      # Main entry point & top-level navigation routing
├── theme.py                    # Deep Forest design system, CSS styles, & UI helpers
├── README.md                   # Application documentation
├── models/
│   └── uwsn_graph.py           # Node, Link, FailureConfig, Dijkstra, & Templates
├── components/
│   ├── network_canvas.py       # Large interactive HTML5/SVG network builder canvas
│   └── sim_player.py           # Animated packet forwarding & self-healing player
├── views/
│   ├── overview.py             # Section 1: Overview & 3-stage animated schematic
│   ├── build_network.py        # Section 2: Canvas, property editors, & fault injection
│   ├── simulation.py           # Section 3: Sim player, telemetry HUD, & incident card
│   └── tested_results.py       # Section 4: Verified benchmark & demonstration results
└── utils/
    └── benchmark_loader.py     # Safe read-only loader for historical NS-3 results
```

# Self-Healing Underwater Wireless Sensor Networks using Reinforcement Learning

B.Tech Minor Project 2026-27 · NIST University · Project ID 37139

Underwater sensors pass data hop by hop to a sink at the surface using sound. When a relay sensor fails, every packet sent to it is lost. In this project every sensor learns which neighbours are reliable (Q-learning), detects a failed neighbour from two missed acknowledgements, and switches to the next best neighbour by itself, with no central controller.

- **Simulator:** NS-3.41 with the Aqua-Sim NG underwater module. Our RL routing is written in C++ inside Aqua-Sim NG.
- **Web application:** AquaNet Studio (Python + Streamlit). Build a network, make sensors fail, run NS-3, and watch the packets and Q-values change live.

## What the web app does

| Tab | What you do there |
|---|---|
| Overview | The problem and our idea in plain words |
| Build Network | Load the demo network, draw on an empty canvas or generate any number of sensors; choose which sensors fail and when |
| Simulation | Run one NS-3 simulation and watch the replay, the live Q-tables and the route before and after the failure |
| Training | Train the agent over many episodes (same failure, break the route, or pick sensors); test untrained vs trained |
| Compare | Our method vs rules only, DBR and EEDBR on the same network, failure and seeds |
| Records | Every saved run and every trained agent (read-only) |

## Repository layout

```
aquanet_v2/                 Web application (start file: app.py)
dashboard/requirements.txt  Python packages for the web application
simulation/aqua-sim-ng/     Aqua-Sim NG module with our RL routing (copy into ns-3.41/src/)
simulation/scratch/         NS-3 simulation scripts (copy into ns-3.41/scratch/)
```

`dashboard/` (except `requirements.txt`) is an older version of the app and is not needed.

## Requirements

- Windows 10 or 11 with WSL 2 (Ubuntu 22.04 or 24.04). The app runs on Windows and starts NS-3 inside WSL, so Linux-only or macOS setups are not supported as they are.
- Python 3.10 or newer on Windows.
- About 10 GB free disk space and 30–40 minutes for the first NS-3 build.

## Setup

### 1. Install WSL and the build tools (once)

In PowerShell **as Administrator**, then restart the computer:

```powershell
wsl --install -d Ubuntu-24.04
```

Open **Ubuntu** from the Start menu, create a user, then:

```bash
sudo apt update
sudo apt install -y g++ cmake ninja-build python3 git wget bzip2
```

### 2. Clone this repository on the Windows drive

The repository must be on the C: drive (not inside the Linux home folder), because the app passes `/mnt/c/...` paths to NS-3. In PowerShell:

```powershell
cd $HOME\Documents
git clone -b self-healing-rl-q-learning https://github.com/pgautam1301/Self-Healing-UWSN-Using-Reinforcement-Learning.git UWSN
```

### 3. Build NS-3 with our routing code (in Ubuntu)

Replace `<you>` with your **Windows** user name:

```bash
cd ~
wget https://www.nsnam.org/releases/ns-allinone-3.41.tar.bz2
tar xjf ns-allinone-3.41.tar.bz2

REPO=/mnt/c/Users/<you>/Documents/UWSN
cp -r $REPO/simulation/aqua-sim-ng ~/ns-allinone-3.41/ns-3.41/src/
cp $REPO/simulation/scratch/*.cc ~/ns-allinone-3.41/ns-3.41/scratch/

cd ~/ns-allinone-3.41/ns-3.41
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=default -DNS3_EXAMPLES=OFF -DNS3_TESTS=OFF
ninja -C build scratch_self-healing-verify
```

Check that the program was built and print its full path:

```bash
ls $HOME/ns-allinone-3.41/ns-3.41/build/scratch/ns3.41-self-healing-verify-default
echo $HOME/ns-allinone-3.41/ns-3.41/build/scratch/ns3.41-self-healing-verify-default
```

### 4. Tell the app where NS-3 is

Create the file `aquanet_v2\ns3_path.txt` containing one line: the path printed by the `echo` command above, for example

```
/home/ravi/ns-allinone-3.41/ns-3.41/build/scratch/ns3.41-self-healing-verify-default
```

This file is not stored in git, so every computer keeps its own. (Instead of the file you can set the environment variable `AQUANET_NS3_EXE` to the same path.)

### 5. Install the Python packages (in PowerShell)

```powershell
cd $HOME\Documents\UWSN
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r dashboard\requirements.txt
```

### 6. Start the web app

```powershell
cd $HOME\Documents\UWSN\aquanet_v2
..\venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```

Open http://localhost:8502. Stop the app with Ctrl+C.

## First run

1. **Build Network** → click **Demo network** (sensor 101 fails at 15 s).
2. **Training** → tick **Start from scratch**, 5 episodes, **Train agent**. A new copy has no trained agent, so train once first.
3. **Simulation** → **Run simulation** → press Play: sensor 101 turns red and the packets switch to the backup sensor.
4. **Compare** → **Run comparison** to compare with rules only, DBR and EEDBR.
5. **Records** → every run you made, with its log and Q-tables.

The first run after starting Windows takes 10–15 s while WSL starts; later runs take a few seconds. Trained agents and saved runs are kept on your computer only (`aquanet_v2/trained_agent/`, `aquanet_v2/run_history/`, `results_p10_recovery/`), not in git.

## Troubleshooting

| Problem | Fix |
|---|---|
| "WSL not found" or the first run fails | Run `wsl -e echo ok` in PowerShell once, then try again |
| "NS-3 executable not found" | The path in `aquanet_v2\ns3_path.txt` is wrong; check it with `ls` in Ubuntu and restart the app |
| The build stops with an error | Check that `g++`, `cmake` and `ninja-build` are installed and that `aqua-sim-ng` is in `ns-3.41/src/` |
| You changed the C++ code | Copy the changed files again (step 3) and run `ninja -C build scratch_self-healing-verify` |
| Trained and untrained give the same result | Set a failure in Build Network and train the agent first |

## Team

Narmada Sabat (202321182) · Jiban Kumar Panda (202320327) · Amrit Kumar Patro (202320329) · P Gautam (202312552)

Guide: Prof. Ruchika Padhi

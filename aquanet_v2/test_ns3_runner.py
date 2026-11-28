"""
test_ns3_runner.py - Unit Test Suite for AquaNet v2 NS-3 Runner.
Project: Self-Healing Underwater Wireless Sensor Networks Using Reinforcement Learning
"""

import os
import sys
import json
import time
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Ensure aquanet_v2 is in sys.path
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

from models.uwsn_graph import NetworkGraph, Node, get_template_topology
from utils.ns3_runner import (
    win_to_wsl_path,
    get_unique_run_dir,
    validate_runner_config,
    build_ns3_cli_command,
    run_ns3_simulation,
    is_simulation_running,
    check_wsl_availability,
    check_ns3_binary_in_wsl,
    DEFAULT_NS3_EXECUTABLE,
    DEFAULT_WSL_PREFLIGHT_TIMEOUT_SECONDS,
    STATUS_COMPLETED
)


class TestNS3Runner(unittest.TestCase):
    """Test suite for AquaNet v2 NS-3 runner module."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_ns3_runs_")
        self.graph = get_template_topology("6-Node Verified Self-Healing")

    def tearDown(self):
        # Clean up temporary test directories
        if os.path.isdir(self.temp_dir):
            import shutil
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_win_to_wsl_path_conversion(self):
        """Verify Windows drive letter to WSL mount path conversion."""
        self.assertEqual(
            win_to_wsl_path(r"C:\Users\Gautam\topo.json"),
            "/mnt/c/Users/Gautam/topo.json"
        )
        self.assertEqual(
            win_to_wsl_path("D:/research/data/file.txt"),
            "/mnt/d/research/data/file.txt"
        )
        self.assertEqual(
            win_to_wsl_path("/home/gautam/ns3_p10_out/binary"),
            "/home/gautam/ns3_p10_out/binary"
        )
        self.assertEqual(win_to_wsl_path(""), "")

    def test_02_validate_runner_config_valid(self):
        """Verify valid configurations pass runner parameter validation."""
        valid_cfg = {
            "sim_duration": 60.0,
            "seed": 10,
            "rl_weight": 0.08,
            "traffic_load": "normal",
            "use_16_states": True,
            "continuous_learning": False,
            "self_healing": True
        }
        is_valid, issues = validate_runner_config(valid_cfg)
        self.assertTrue(is_valid, f"Unexpected validation issues: {issues}")
        self.assertEqual(len(issues), 0)

    def test_03_validate_runner_config_invalid_ranges(self):
        """Verify out-of-range parameters are caught by validation."""
        # Negative duration
        is_valid, issues = validate_runner_config({"sim_duration": -10.0})
        self.assertFalse(is_valid)
        self.assertTrue(any("duration" in i for i in issues))

        # Negative seed
        is_valid, issues = validate_runner_config({"seed": 0})
        self.assertFalse(is_valid)
        self.assertTrue(any("seed" in i for i in issues))

        # RL weight out of range
        is_valid, issues = validate_runner_config({"rl_weight": 1.5})
        self.assertFalse(is_valid)
        self.assertTrue(any("RL weight" in i for i in issues))

        # Invalid traffic load
        is_valid, issues = validate_runner_config({"traffic_load": "ultra_fast"})
        self.assertFalse(is_valid)
        self.assertTrue(any("Traffic load" in i for i in issues))

    def test_04_build_ns3_cli_command_args(self):
        """Verify command arguments match NS-3 self-healing-verify.cc CLI options."""
        cfg = {
            "sim_duration": 75.0,
            "seed": 1234,
            "rl_weight": 0.12,
            "traffic_load": "high",
            "use_16_states": True,
            "continuous_learning": True,
            "self_healing": True,
            "range": 260.0
        }
        cmd = build_ns3_cli_command(cfg, "/mnt/c/topo.json", executable=DEFAULT_NS3_EXECUTABLE)

        self.assertEqual(cmd[0], "wsl")
        self.assertEqual(cmd[1], "-e")
        self.assertEqual(cmd[2], DEFAULT_NS3_EXECUTABLE)
        self.assertIn("--scenario=custom", cmd)
        self.assertIn("--customTopologyPath=/mnt/c/topo.json", cmd)
        self.assertIn("--simStop=75.0", cmd)
        self.assertIn("--runNumber=1234", cmd)
        self.assertIn("--rlWeight=0.12", cmd)
        self.assertIn("--use16States=true", cmd)
        self.assertIn("--continuousLearning=true", cmd)
        self.assertIn("--selfHealing=true", cmd)
        self.assertIn("--trafficLoad=high", cmd)
        self.assertIn("--range=260.0", cmd)

    def test_05_get_unique_run_dir_no_overwrite(self):
        """Verify unique directory naming and collision avoidance."""
        dir1 = get_unique_run_dir(self.temp_dir, run_label="test_run")
        self.assertTrue(os.path.isdir(dir1))
        self.assertIn("run_", os.path.basename(dir1))
        self.assertIn("test_run", os.path.basename(dir1))

        # Immediate second call must create distinct directory
        dir2 = get_unique_run_dir(self.temp_dir, run_label="test_run")
        self.assertTrue(os.path.isdir(dir2))
        self.assertNotEqual(dir1, dir2)

    def test_06_invalid_topology_type_rejected(self):
        """Verify invalid topology argument types return early validation error."""
        res = run_ns3_simulation(
            topology=12345,  # Invalid type
            output_base_dir=self.temp_dir,
            skip_wsl_check=True
        )
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_ERROR")
        self.assertIn("Invalid topology argument type", res["message"])

    def test_07_invalid_topology_json_file_rejected(self):
        """Verify non-existent or malformed topology JSON file is rejected."""
        # Non-existent
        res = run_ns3_simulation(
            topology="C:/non_existent_topology_file_xyz.json",
            output_base_dir=self.temp_dir,
            skip_wsl_check=True
        )
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "VALIDATION_ERROR")
        self.assertIn("File does not exist", res["message"])

    def test_08_run_simulation_with_graph_creates_artifacts(self):
        """Verify running simulation from NetworkGraph generates all metadata artifacts."""
        # Mock subprocess execution to simulate successful NS-3 run
        mock_output = (
            "[CUSTOM-TOPO-LOADED] Loaded 6 nodes\n"
            "[SOURCE-TX] PacketUID=1 Size=40 Time=2.0s\n"
            "[FAULT-INJECT] Time=25.0s Failing NodeAddr=101\n"
            "[RL-DECISION] Candidate=102 Score=0.88\n"
            "[SINK-RX] PacketUID=1 Bytes=40 Time=3.5s\n"
        )

        with patch("subprocess.Popen") as mock_popen:
            process_mock = MagicMock()
            process_mock.communicate.return_value = (mock_output, None)
            process_mock.returncode = 0
            mock_popen.return_value = process_mock

            res = run_ns3_simulation(
                topology=self.graph,
                config={"sim_duration": 60.0, "seed": 10},
                run_label="unit_test_run",
                output_base_dir=self.temp_dir,
                skip_wsl_check=True
            )

            self.assertTrue(res["success"])
            self.assertEqual(res["status"], "SUCCESS")
            self.assertEqual(res["exit_code"], 0)

            # Verify files were created in unique output directory
            out_dir = res["output_dir"]
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "simulation.log")))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "run_config.json")))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "command.txt")))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "topology_used.json")))

            # Verify topology_used.json is valid NS-3 custom JSON
            with open(os.path.join(out_dir, "topology_used.json"), "r") as f:
                topo_data = json.load(f)
            self.assertEqual(topo_data["format_version"], "1.0")
            self.assertEqual(topo_data["node_count"], 6)

    def test_09_timeout_handling(self):
        """Verify runner terminates process and returns TIMEOUT status on timeout expiration."""
        import subprocess

        with patch("subprocess.Popen") as mock_popen:
            process_mock = MagicMock()
            process_mock.communicate.side_effect = subprocess.TimeoutExpired(cmd=["wsl"], timeout=5.0)
            mock_popen.return_value = process_mock

            res = run_ns3_simulation(
                topology=self.graph,
                output_base_dir=self.temp_dir,
                timeout_seconds=5.0,
                skip_wsl_check=True
            )

            self.assertFalse(res["success"])
            self.assertEqual(res["status"], "TIMEOUT")
            self.assertIn("timed out", res["message"])
            self.assertTrue(process_mock.kill.called)

    def test_10_execution_failure_handling(self):
        """Verify non-zero process returncode is reported as an execution error."""
        with patch("subprocess.Popen") as mock_popen:
            process_mock = MagicMock()
            process_mock.communicate.return_value = ("Segmentation fault inside NS-3\n", None)
            process_mock.returncode = 139  # SIGSEGV
            mock_popen.return_value = process_mock

            res = run_ns3_simulation(
                topology=self.graph,
                output_base_dir=self.temp_dir,
                skip_wsl_check=True
            )

            self.assertFalse(res["success"])
            self.assertEqual(res["status"], "EXECUTION_ERROR")
            self.assertEqual(res["exit_code"], 139)
            self.assertIn("139", res["message"])

    def test_11_preflight_timeout_configurable_and_valid(self):
        """Verify WSL preflight timeout defaults >=30s and supports config/env overrides."""
        self.assertGreaterEqual(DEFAULT_WSL_PREFLIGHT_TIMEOUT_SECONDS, 30.0)
        self.assertLessEqual(DEFAULT_WSL_PREFLIGHT_TIMEOUT_SECONDS, 60.0)
        self.assertEqual(
            DEFAULT_NS3_EXECUTABLE,
            "/home/gautam/ns3_p10_out/scratch/ns3.41-self-healing-verify-default"
        )

        # Config validation for wsl_preflight_timeout
        ok_valid, issues_valid = validate_runner_config({"wsl_preflight_timeout": 45.0})
        self.assertTrue(ok_valid, issues_valid)

        ok_bad, issues_bad = validate_runner_config({"wsl_preflight_timeout": 0.2})
        self.assertFalse(ok_bad)
        self.assertTrue(any("preflight timeout" in i.lower() for i in issues_bad))

        # Environment override propagation
        with patch.dict(os.environ, {"AQUANET_WSL_PREFLIGHT_TIMEOUT": "52.5"}):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0, stdout=b"", stderr=b"")
                ok, _ = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE)
                self.assertTrue(ok)
                self.assertEqual(mock_run.call_args.kwargs.get("timeout"), 52.5)

    def test_12_slow_wsl_startup_handled_without_false_missing_error(self):
        """Verify slow WSL responses and cold-boot TimeoutExpired recovery work without false missing-binary errors."""
        import subprocess

        # Case A: Slow WSL response (>5s simulated wait) still succeeds within default 45s timeout
        def slow_then_ok(cmd, **kwargs):
            self.assertGreaterEqual(kwargs.get("timeout", 0), 30.0)
            return MagicMock(returncode=0, stdout=b"", stderr=b"")

        with patch("subprocess.run", side_effect=slow_then_ok):
            ok, msg = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE)
            self.assertTrue(ok, msg)
            self.assertIn("Executable verified inside WSL", msg)

        # Case B: Cold attempt 1 times out, warm retry attempt 2 succeeds
        with patch(
            "subprocess.run",
            side_effect=[
                subprocess.TimeoutExpired(cmd=["wsl", "test", "-x"], timeout=10.0),
                MagicMock(returncode=0, stdout=b"", stderr=b"")
            ]
        ) as mock_run:
            ok, msg = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE, timeout_seconds=10.0, warm_retries=1)
            self.assertTrue(ok, msg)
            self.assertEqual(mock_run.call_count, 2)

        # Case C: Persistent timeout reports WSL timeout cleanly, NOT "not found"
        with patch(
            "subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd=["wsl", "test", "-x"], timeout=12.0)
        ):
            ok, msg = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE, timeout_seconds=12.0, warm_retries=1)
            self.assertFalse(ok)
            self.assertIn("timed out", msg.lower())
            self.assertNotIn("not found", msg.lower())

        # Full runner check preserves clear WSL Environment Error on preflight timeout
        with patch(
            "subprocess.run",
            side_effect=[
                MagicMock(returncode=0, stdout=b"", stderr=b""),  # wsl --status ok
                subprocess.TimeoutExpired(cmd=["wsl", "test", "-x"], timeout=15.0),
                subprocess.TimeoutExpired(cmd=["wsl", "test", "-x"], timeout=15.0),
            ]
        ):
            res = run_ns3_simulation(
                topology=self.graph,
                config={"wsl_preflight_timeout": 15.0},
                output_base_dir=self.temp_dir,
                skip_wsl_check=False
            )
            self.assertFalse(res["success"])
            self.assertIn("WSL Environment Error", res["message"])
            self.assertIn("timed out", res["message"].lower())

    def test_13_genuine_missing_executable_and_wsl_errors_not_hidden(self):
        """Verify genuine missing binary and WSL host errors are surfaced distinctly."""
        # Missing binary: POSIX test -x returns 1 cleanly with no stderr -> no spurious retry
        with patch("subprocess.run", return_value=MagicMock(returncode=1, stdout=b"", stderr=b"")) as mock_run:
            ok, msg = check_ns3_binary_in_wsl("/home/gautam/missing_binary")
            self.assertFalse(ok)
            self.assertEqual(mock_run.call_count, 1)
            self.assertIn("not found or not executable", msg)

        # Genuine WSL error (UTF-16LE stderr on Windows) -> surfaced cleanly, not mislabeled missing
        wsl_err = "WSL launch failed: catastrophic failure".encode("utf-16-le")
        with patch("subprocess.run", return_value=MagicMock(returncode=255, stdout=b"", stderr=wsl_err)):
            ok, msg = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE)
            self.assertFalse(ok)
            self.assertIn("WSL error", msg)
            self.assertIn("catastrophic failure", msg)

        # WSL unavailable (FileNotFoundError)
        with patch("subprocess.run", side_effect=FileNotFoundError()):
            wsl_ok, wsl_msg = check_wsl_availability()
            self.assertFalse(wsl_ok)
            self.assertIn("wsl.exe", wsl_msg)

    def test_14_real_wsl_preflight_and_streamlit_simulation_start(self):
        """
        Real WSL integration check:
        1. Valid default executable passes preflight check.
        2. Non-existent executable in WSL fails with genuine missing-executable error.
        3. Simulation page in Streamlit AppTest starts real NS-3 simulation cleanly without skipping WSL check.
        """
        import shutil
        from streamlit.testing.v1 import AppTest

        # 1. Valid executable inside real WSL
        ok_valid, msg_valid = check_ns3_binary_in_wsl(DEFAULT_NS3_EXECUTABLE)
        self.assertTrue(ok_valid, msg_valid)

        # 2. Genuinely missing executable inside real WSL
        ok_miss, msg_miss = check_ns3_binary_in_wsl("/home/gautam/ns3_p10_out/scratch/nonexistent_bin_xyz_999")
        self.assertFalse(ok_miss)
        self.assertIn("not found or not executable", msg_miss)

        # 3. Start real NS-3 simulation from Streamlit Simulation page
        app_path = os.path.join(_TEST_DIR, "app.py")
        at = AppTest.from_file(app_path, default_timeout=30)
        at.run()
        at.session_state["pending_nav"] = "Simulation"
        at.session_state["network_graph"] = self.graph
        at.run()
        self.assertFalse(at.exception, f"Simulation view raised error: {at.exception}")

        # Configure small packet count for fast real verification run, then click Run NS-3 Simulation
        at.number_input(key="cfg_packet_count").set_value(10).run()
        at.button(key="btn_run_ns3_sim").click().run()
        self.assertFalse(at.exception, f"Run click raised error: {at.exception}")

        ctx = at.session_state["active_sim_context"] if "active_sim_context" in at.session_state else None
        sim_res = at.session_state["last_sim_result"] if "last_sim_result" in at.session_state else None
        output_dir = None

        try:
            if ctx is not None:
                output_dir = ctx.output_dir
                if ctx.thread is not None:
                    ctx.thread.join(timeout=60.0)
                self.assertEqual(ctx.status, STATUS_COMPLETED, f"NS-3 run did not complete: {ctx.error_message}")
                self.assertEqual(ctx.exit_code, 0)
                self.assertGreater(ctx.lines_written, 0)

                # Re-run Streamlit UI once finished to verify completion transition
                at.run()
                self.assertFalse(at.exception)
                sim_res = at.session_state["last_sim_result"] if "last_sim_result" in at.session_state else None
            else:
                # Simulation finished rapidly before fragment rerun exited; verify sim_res was recorded
                alert_msg = at.session_state["sim_alert"] if "sim_alert" in at.session_state else None
                self.assertIsNotNone(sim_res, f"Simulation failed to start: {alert_msg}")
                output_dir = sim_res.get("output_dir")

            self.assertTrue(sim_res and sim_res.get("success"), f"Expected successful run, got: {sim_res}")
            self.assertIsNotNone(at.session_state["last_parsed_data"])
        finally:
            if output_dir and os.path.isdir(output_dir):
                shutil.rmtree(output_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

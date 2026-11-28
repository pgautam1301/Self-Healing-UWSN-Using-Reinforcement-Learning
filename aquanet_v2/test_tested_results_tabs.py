"""
test_tested_results_tabs.py - Verification suite for separated Training History and Simulation History tabs.
Tests genuine disk corpus loading, zero fabricated records, Streamlit AppTest rendering,
zero PyArrow mixed-type errors, and intact Step 8.2.3 Simulation History modal replay.
"""

import os
import sys
import tempfile
import shutil

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from views.tested_results import (
    DEFAULT_RESULTS_P10_DIR,
    load_training_history_data,
    load_training_qtable_file,
    parse_pretrain_log_config,
)


def test_real_training_corpus_loader():
    print("[Test 1] Verifying genuine disk training corpus & counts...")
    data = load_training_history_data(DEFAULT_RESULTS_P10_DIR)
    assert data["available"] is True, "results_p10_recovery corpus must be found"
    assert data["fc_count"] == 640, f"Expected 640 final_comparison runs, got {data['fc_count']}"
    assert data["gen_count"] == 270, f"Expected 270 generalisation runs, got {data['gen_count']}"
    assert data["cl_count"] == 80, f"Expected 80 continuous_learning runs, got {data['cl_count']}"
    assert data["ms_count"] == 120, f"Expected 120 multiseed runs, got {data['ms_count']}"
    assert data["total_csv_runs"] == 1110, f"Expected 1110 total CSV suite runs, got {data['total_csv_runs']}"
    assert data["total_continuous_runs"] == 810, f"Expected 810 continuous RL runs, got {data['total_continuous_runs']}"
    assert data["total_q_updates"] == 56069, f"Expected 56069 Q-updates, got {data['total_q_updates']}"
    assert data["cl_progress_rows"] == 15045, f"Expected 15045 q_learning_progress rows, got {data['cl_progress_rows']}"
    assert data["non_dash_logs"] >= 1110, f"Expected >=1110 archived logs, got {data['non_dash_logs']}"

    pre_cfg = data["pretrain_cfg"]
    assert pre_cfg["available"] is True, "pretrain_dense.log must be parsed"
    assert pre_cfg["q_init"].get("Alpha") == "0.1"
    assert pre_cfg["q_init"].get("Gamma") == "0.9"
    assert pre_cfg["q_init"].get("Epsilon") == "0.1"
    assert len(pre_cfg["init_nodes"]) == 12

    qtables = data["qtables"]
    assert len(qtables) == 4, f"Expected 4 preserved Q-table files, got {len(qtables)}"
    models = [q["model_type"] for q in qtables]
    assert "16_STATE" in models and "8_STATE" in models, f"Unexpected Q-table models: {models}"

    # Verify empty directory returns empty/unavailable (no fabricated fallback data)
    with tempfile.TemporaryDirectory() as tmpdir:
        empty_data = load_training_history_data(tmpdir)
        assert empty_data["available"] is False
        assert empty_data["total_csv_runs"] == 0
        assert empty_data["total_q_updates"] == 0
        assert empty_data["qtables"] == []
    print("  -> Passed!")


def _assert_no_errors(at, label: str):
    assert not at.exception, f"[{label}] AppTest raised exception(s): {[e.value for e in at.exception]}"
    for elem in at.error:
        assert "ArrowTypeError" not in str(elem.value), f"[{label}] ArrowTypeError: {elem.value}"
        raise AssertionError(f"[{label}] Unexpected st.error: {elem.value}")


def test_streamlit_tabs_and_interactions():
    print("[Test 2] Verifying Streamlit AppTest rendering of both tabs & interactions...")
    from streamlit.testing.v1 import AppTest

    app_path = os.path.join(_THIS_DIR, "app.py")
    at = AppTest.from_file(app_path, default_timeout=25)
    at.session_state["pending_nav"] = "Tested Results"
    # Point simulation history read-only to real saved_simulations if present
    real_saved_dir = os.path.join(_THIS_DIR, "saved_simulations")
    at.session_state["saved_sims_dir_override"] = real_saved_dir
    at.run()
    _assert_no_errors(at, "Initial Tested Results")

    tab_labels = [t.label for t in at.tabs]
    assert "Training History" in tab_labels, f"Missing 'Training History' tab in {tab_labels}"
    assert "Simulation History" in tab_labels, f"Missing 'Simulation History' tab in {tab_labels}"

    # Exercise all Performance Summary datasets
    summary_opts = at.selectbox(key="train_hist_summary_select").options
    assert len(summary_opts) == 6
    for opt in summary_opts:
        at.selectbox(key="train_hist_summary_select").select(opt).run()
        _assert_no_errors(at, f"Summary: {opt}")

    # Exercise all Q-Table selections
    qt_opts = at.selectbox(key="train_hist_qtable_select").options
    assert len(qt_opts) == 4
    for opt in qt_opts:
        at.selectbox(key="train_hist_qtable_select").select(opt).run()
        _assert_no_errors(at, f"QTable: {opt}")

    # Exercise all Browse Dataset selectors
    browse_opts = at.selectbox(key="train_hist_browse_select").options
    assert len(browse_opts) == 5
    for opt in browse_opts:
        at.selectbox(key="train_hist_browse_select").select(opt).run()
        _assert_no_errors(at, f"Browse: {opt}")

    # Exercise real Simulation History Open Details modal if user already has saved simulation(s)
    open_btns = [b for b in at.button if getattr(b, "key", "").startswith("btn_open_sim_")]
    if open_btns:
        open_btns[0].click().run()
        _assert_no_errors(at, "Open Simulation Details Modal (Real Store)")

    # Verify Simulation History cleanly handles an empty isolated store while Training History remains intact
    with tempfile.TemporaryDirectory() as empty_sim_dir:
        at2 = AppTest.from_file(app_path, default_timeout=25)
        at2.session_state["pending_nav"] = "Tested Results"
        at2.session_state["saved_sims_dir_override"] = empty_sim_dir
        at2.run()
        _assert_no_errors(at2, "Empty Simulation Store + Full Training History")
        assert any("No Saved Simulations Yet" in str(m.value) for m in at2.markdown)
        assert any(t.label == "Training History" for t in at2.tabs)

    print("  -> Passed!")


if __name__ == "__main__":
    test_real_training_corpus_loader()
    test_streamlit_tabs_and_interactions()
    print("\nALL TESTED RESULTS TAB TESTS PASSED!")

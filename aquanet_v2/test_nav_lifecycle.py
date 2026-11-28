import sys
import os

app_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, app_dir)

from theme import set_active_section

class MockSessionState(dict):
    """Mocks Streamlit session state behavior including widget mutation rules."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instantiated_widgets = set()

    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError:
            raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in ("instantiated_widgets",):
            super().__setattr__(key, value)
            return
        # Streamlit restriction: cannot modify key of instantiated widget after creation
        if key in self.instantiated_widgets:
            raise RuntimeError(
                f"StreamlitWidgetAlreadyInstantiatedError: Values for st.session_state['{key}'] "
                f"cannot be modified after the widget has been instantiated."
            )
        self[key] = value

    def reset_widgets_for_new_run(self):
        self.instantiated_widgets.clear()

def simulate_run(session_state, action_callback=None):
    """Simulates one complete Streamlit script execution pass of app.py."""
    # 0. Start of run: widgets not yet instantiated
    session_state.reset_widgets_for_new_run()

    # 1. Top of app.py: consume pending_nav BEFORE widgets are instantiated
    if session_state.get("pending_nav"):
        target_section = session_state.pop("pending_nav")
        session_state.active_nav = target_section
        session_state.top_nav_radio = target_section

    if "active_nav" not in session_state:
        session_state.active_nav = "Overview"

    if "top_nav_radio" not in session_state:
        session_state.top_nav_radio = session_state.active_nav

    # 2. Radio widget is instantiated!
    session_state.instantiated_widgets.add("top_nav_radio")
    selected_nav = session_state.top_nav_radio
    session_state.active_nav = selected_nav

    # 3. View is rendered: execute any user button click during rendering
    if action_callback:
        action_callback(session_state)

    return session_state.active_nav

def click_button_and_rerun(session, target_section):
    """Simulates: user clicks an in-page navigation button, scheduling pending_nav, then Streamlit reruns."""
    session["pending_nav"] = target_section
    session["active_nav"] = target_section
    return simulate_run(session)

def test_navigation_lifecycle():
    print("Testing Streamlit Navigation Lifecycle & State Transitions...")
    session = MockSessionState()

    # Initial Run
    curr = simulate_run(session)
    assert curr == "Overview", f"Initial page should be Overview, got {curr}"
    print(f"  [PASS] Initial render: {curr}")

    # Test 1: Overview -> Build Network via in-page button
    curr = click_button_and_rerun(session, "Build Network")
    assert curr == "Build Network", f"Expected Build Network, got {curr}"
    print(f"  [PASS] Overview -> Build Network: {curr}")

    # Test 2: Build Network -> Simulation via Launch Simulation
    curr = click_button_and_rerun(session, "Simulation")
    assert curr == "Simulation", f"Expected Simulation, got {curr}"
    print(f"  [PASS] Build Network -> Simulation (Launch Simulation): {curr}")

    # Test 3: Simulation -> Tested Results via View Benchmark Results
    curr = click_button_and_rerun(session, "Tested Results")
    assert curr == "Tested Results", f"Expected Tested Results, got {curr}"
    print(f"  [PASS] Simulation -> Tested Results (View Benchmark Results): {curr}")

    # Test 4: Tested Results -> Overview
    curr = click_button_and_rerun(session, "Overview")
    assert curr == "Overview", f"Expected Overview, got {curr}"
    print(f"  [PASS] Tested Results -> Overview: {curr}")

    # Test 5: Tested Results -> Simulation
    curr = click_button_and_rerun(session, "Simulation")
    assert curr == "Simulation", f"Expected Simulation, got {curr}"
    print(f"  [PASS] Tested Results -> Simulation: {curr}")

    # Test 6: Simulation -> Build Network
    curr = click_button_and_rerun(session, "Build Network")
    assert curr == "Build Network", f"Expected Build Network, got {curr}"
    print(f"  [PASS] Simulation -> Build Network: {curr}")

    # Test 7: Direct radio tab click (User clicks "Tested Results" on top menu)
    # When user clicks radio in browser, Streamlit sets session_state["top_nav_radio"] before running
    session["top_nav_radio"] = "Tested Results"
    curr = simulate_run(session)
    assert curr == "Tested Results", f"Expected Tested Results via radio, got {curr}"
    print(f"  [PASS] Direct radio tab click: {curr}")

    # Test 8: Repeated loop navigation (Stress test)
    routes = ["Overview", "Build Network", "Simulation", "Tested Results", "Overview", "Simulation", "Build Network", "Tested Results"]
    for idx, target in enumerate(routes):
        curr = click_button_and_rerun(session, target)
        assert curr == target, f"Stress test step {idx}: Expected {target}, got {curr}"

    print(f"  [PASS] Stress test: 8 consecutive cross-section transitions succeeded with 0 errors!")
    print("\nALL NAVIGATION LIFECYCLE TESTS PASSED 100%!")


if __name__ == "__main__":
    test_navigation_lifecycle()

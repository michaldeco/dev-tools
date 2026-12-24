import pytest

from dev_tools import power_boost
from dev_tools.power_boost import (
    BUSY_SECONDS,
    CALM_SECONDS,
    INTERVAL_S,
    LoadDetector,
    PowerBoost,
)

BUSY_STEPS = BUSY_SECONDS // INTERVAL_S
CALM_STEPS = CALM_SECONDS // INTERVAL_S


@pytest.fixture
def tlp(monkeypatch):
    """A stand-in for TLP, so tests never change the real power profile."""
    state = {"profile": "balanced"}

    def switch(expected, target, reason):
        if state["profile"] != expected:
            return False
        state["profile"] = target
        return True

    monkeypatch.setattr(power_boost, "switch", switch)
    return state


def run(boost, usage, steps, charging=True):
    for _ in range(steps):
        boost.step(usage, charging)


def test_boosts_during_a_sustained_load_and_goes_back_after(tlp):
    boost = PowerBoost(LoadDetector())
    run(boost, 90, BUSY_STEPS - 1)
    assert tlp["profile"] == "balanced"
    run(boost, 90, 1)
    assert tlp["profile"] == "performance"
    run(boost, 5, CALM_STEPS - 1)
    assert tlp["profile"] == "performance"
    run(boost, 5, 1)
    assert tlp["profile"] == "balanced"


def test_a_profile_picked_by_hand_is_left_alone(tlp):
    tlp["profile"] = "power-saver"
    boost = PowerBoost(LoadDetector())
    run(boost, 90, BUSY_STEPS)
    run(boost, 5, CALM_STEPS)
    assert tlp["profile"] == "power-saver"


def test_no_boost_on_battery(tlp):
    run(PowerBoost(LoadDetector()), 90, BUSY_STEPS * 2, charging=False)
    assert tlp["profile"] == "balanced"


@pytest.mark.skip(reason="TODO(exercise)")
def test_a_pause_in_the_load_does_not_end_the_boost(tlp):
    # TODO(exercise): show that calm has to last CALM_SECONDS in one go.
    # 1. Start a boost, as in the first test.
    # 2. Be calm for one step less than needed, then use 30 % for one step
    #    (between the two limits), then be calm for one step less again.
    # 3. The profile must still be "performance". One more calm step ends it.
    # Then remove the skip mark. Which line of LoadDetector.update does this
    # test protect? Break that line and watch the test fail.
    raise NotImplementedError

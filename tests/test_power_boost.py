import pytest
from typer.testing import CliRunner

from dev_tools import power_boost
from dev_tools.power_boost import (
    BUSY_SECONDS,
    CALM_SECONDS,
    INTERVAL_S,
    RETRY_SECONDS,
    LoadDetector,
    PowerBoost,
    app,
    on_ac,
)

BUSY_STEPS = BUSY_SECONDS // INTERVAL_S
CALM_STEPS = CALM_SECONDS // INTERVAL_S
RETRY_STEPS = RETRY_SECONDS // INTERVAL_S + 1


class FakeTlp:
    """A stand-in for tlpctl, so tests never change the real power profile."""

    def __init__(self):
        self.profile = "balanced"
        self.set_by_hand = "balanced"  # what TLP returns to after a hold
        self.holds = ""
        self.refuses = False

    def __call__(self, command, profile=None):
        if command == "get":
            return self.profile
        if command == "list-holds":
            return self.holds
        if self.refuses:
            return None
        self.profile = self.set_by_hand = profile
        self.holds = ""
        return ""


@pytest.fixture
def tlp(monkeypatch):
    fake = FakeTlp()
    monkeypatch.setattr(power_boost, "tlpctl", fake)
    monkeypatch.setattr(power_boost.time, "sleep", lambda _: None)
    return fake


@pytest.fixture
def boost(tlp, tmp_path):
    return PowerBoost(LoadDetector(), tmp_path / "state" / "boosted")


def run(boost, usage, steps, charging=True):
    for _ in range(steps):
        boost.step(usage, charging)


def test_boosts_during_a_sustained_load_and_goes_back_after(boost, tlp):
    run(boost, 90, BUSY_STEPS - 1)
    assert tlp.profile == "balanced"
    run(boost, 90, 1)
    assert tlp.profile == "performance"
    run(boost, 5, CALM_STEPS - 1)
    assert tlp.profile == "performance"
    run(boost, 5, 1)
    assert tlp.profile == "balanced"


def test_a_profile_picked_by_hand_is_left_alone(boost, tlp):
    tlp.profile = "power-saver"
    run(boost, 90, BUSY_STEPS)
    run(boost, 5, CALM_STEPS)
    assert tlp.profile == "power-saver"


def test_no_boost_on_battery(boost, tlp):
    run(boost, 90, BUSY_STEPS * 2, charging=False)
    assert tlp.profile == "balanced"


def test_a_refused_switch_back_is_retried(boost, tlp):
    run(boost, 90, BUSY_STEPS)
    tlp.refuses = True
    run(boost, 5, CALM_STEPS)
    assert tlp.profile == "performance"
    tlp.refuses = False
    run(boost, 5, RETRY_STEPS)
    assert tlp.profile == "balanced"


def test_the_next_run_ends_a_boost_that_was_left_on(boost, tlp):
    run(boost, 90, BUSY_STEPS)
    run(PowerBoost(LoadDetector(), boost.marker), 5, 1)
    assert tlp.profile == "balanced"
    assert not boost.marker.exists()


def test_a_running_job_keeps_its_hold(boost, tlp):
    run(boost, 90, BUSY_STEPS)
    tlp.holds = "Hold: performance"
    run(boost, 5, CALM_STEPS)
    assert (tlp.profile, tlp.holds) == ("performance", "Hold: performance")
    tlp.holds = ""
    run(boost, 5, RETRY_STEPS)
    assert tlp.profile == "balanced"


@pytest.mark.parametrize("profile", ["power-saver", "performance"])
def test_unplugging_ends_the_boost_for_good(boost, tlp, profile):
    run(boost, 90, BUSY_STEPS)
    tlp.profile = profile  # TLP's own switch, or a boost that came just after it
    run(boost, 90, 1, charging=False)
    assert (tlp.profile, tlp.set_by_hand) == ("power-saver", "power-saver")


def test_a_short_unplugging_does_not_leave_performance_remembered(boost, tlp):
    run(boost, 90, BUSY_STEPS)
    tlp.profile = "balanced"  # unplugged and plugged in again between two steps
    run(boost, 5, CALM_STEPS)
    assert tlp.set_by_hand == "balanced"


def test_calm_must_be_lower_than_busy():
    result = CliRunner().invoke(app, ["--busy", "5"])
    assert result.exit_code == 2


def test_a_supply_that_disappears_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(power_boost, "POWER_SUPPLIES", tmp_path)
    (tmp_path / "mouse").mkdir()  # listed, but its files are gone
    (tmp_path / "AC").mkdir()
    (tmp_path / "AC/type").write_text("Mains\n")
    (tmp_path / "AC/online").write_text("1\n")
    monkeypatch.setattr(
        type(tmp_path), "iterdir", lambda _: iter([tmp_path / "mouse", tmp_path / "AC"])
    )
    assert on_ac()


@pytest.mark.skip(reason="TODO(exercise)")
def test_a_pause_in_the_load_does_not_end_the_boost(boost, tlp):
    # TODO(exercise): show that calm has to last CALM_SECONDS in one go.
    # 1. Start a boost, as in the first test.
    # 2. Be calm for one step less than needed, then use 30 % for one step
    #    (between the two limits), then be calm for one step less again.
    # 3. The profile must still be "performance". One more calm step ends it.
    # Then remove the skip mark. Which line of LoadDetector.update does this
    # test protect? Break that line and watch the test fail.
    raise NotImplementedError

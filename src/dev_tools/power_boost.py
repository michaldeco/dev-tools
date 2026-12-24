"""Performance power profile while the CPU is under sustained load (Linux, TLP).

TLP picks the base profile from the power source; this adds a boost on top.
Setup, behaviour and the reasons for its limits: docs/power-boost.md.
"""

import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Annotated

import typer

INTERVAL_S = 5
"""Seconds between two looks at the CPU."""

BUSY_PERCENT = 40
"""CPU use that counts as load, of all cores together (one core of 16 is ~6 %)."""

CALM_PERCENT = 20
"""CPU use below which a load is ending. Lower than BUSY_PERCENT, so use that
hovers around one limit doesn't flip the profile back and forth."""

BUSY_SECONDS = 15
"""How long the load must last before boosting; shorter bursts are ignored."""

CALM_SECONDS = 60
"""How long calm must last before the load counts as over."""

BASE_PROFILE = "balanced"
BOOST_PROFILE = "performance"

POWER_SUPPLIES = Path("/sys/class/power_supply")


class LoadDetector:
    """Tells when a sustained CPU load starts and ends.

    Parameters
    ----------
    busy, calm
        CPU use in percent that starts a load, and below which it ends.

    Attributes
    ----------
    loaded
        Whether a load is going on.
    streak_s
        Seconds in a row that pointed to the other state.
    """

    def __init__(self, busy: float = BUSY_PERCENT, calm: float = CALM_PERCENT) -> None:
        self.busy = busy
        self.calm = calm
        self.reset()

    def reset(self) -> None:
        """Forget the current load, as if just started."""
        self.loaded = False
        self.streak_s = 0

    def update(self, usage: float) -> bool:
        """Take in the CPU use of the last interval.

        Parameters
        ----------
        usage
            Average CPU use over the last INTERVAL_S seconds, in percent.

        Returns
        -------
        bool
            True if a load has just started or ended (see `loaded`).
        """
        changing = usage < self.calm if self.loaded else usage >= self.busy
        self.streak_s = self.streak_s + INTERVAL_S if changing else 0
        if self.streak_s < (CALM_SECONDS if self.loaded else BUSY_SECONDS):
            return False
        self.loaded = not self.loaded
        self.streak_s = 0
        return True


def on_ac() -> bool:
    """Whether the charger is connected.

    Returns
    -------
    bool
        False also when the machine reports no charger at all.
    """
    for supply in POWER_SUPPLIES.iterdir():
        if (supply / "type").read_text().strip() == "Mains":
            return (supply / "online").read_text().strip() == "1"
    return False


def cpu_times(stat: str) -> tuple[int, int]:
    """CPU time since boot, summed over all cores.

    Parameters
    ----------
    stat
        The content of /proc/stat.

    Returns
    -------
    tuple of int
        Idle and total time, in clock ticks. Waiting for a disk is idle: a
        faster CPU profile wouldn't help.

    Examples
    --------
    >>> cpu_times("cpu  10 0 20 60 5 0 5 0 0 0")
    (65, 100)
    """
    # user nice system idle iowait irq softirq steal; guest time is already in user
    fields = [int(value) for value in stat.splitlines()[0].split()[1:9]]
    return fields[3] + fields[4], sum(fields)


def get_profile() -> str:
    """The active power profile.

    Returns
    -------
    str
        For example "balanced"; empty if tlpctl can't tell.
    """
    result = subprocess.run(["tlpctl", "get"], capture_output=True, text=True, timeout=30)
    return result.stdout.strip()


def switch(expected: str, target: str, reason: str) -> bool:
    """Change the profile, unless someone else has changed it meanwhile.

    Sets the profile instead of holding it (`tlpctl launch`): when a hold
    ends, TLP goes back to the last profile picked by hand, which can be the
    wrong one after the charger was plugged in or out (TLP 1.11, 2026-12-24).

    Parameters
    ----------
    expected
        The profile that must be active; any other one was picked by hand.
    target
        The profile to change to.
    reason
        Why, for the log.

    Returns
    -------
    bool
        Whether the profile was changed.
    """
    current = get_profile()
    if current != expected:
        print(f"{reason}: profile is {current!r}, leaving it alone", flush=True)
        return False
    result = subprocess.run(["tlpctl", "set", target], timeout=30)
    print(f"{reason}: {expected} -> {target} (exit {result.returncode})", flush=True)
    return result.returncode == 0


class PowerBoost:
    """Switches the profile when a load starts or ends.

    Parameters
    ----------
    detector
        Decides what counts as a load.

    Attributes
    ----------
    boosted
        Whether the performance profile was turned on here, not by hand.
    """

    def __init__(self, detector: LoadDetector) -> None:
        self.detector = detector
        self.boosted = False

    def step(self, usage: float, charging: bool) -> None:
        """React to the last interval.

        Parameters
        ----------
        usage
            Average CPU use over the interval, in percent.
        charging
            Whether the charger is connected. On battery the boost is only
            forgotten: TLP has already chosen the battery profile.
        """
        if not charging:
            self.detector.reset()
            self.boosted = False
        elif self.detector.update(usage):
            if self.detector.loaded:
                self.boosted = switch(BASE_PROFILE, BOOST_PROFILE, "sustained load")
            else:
                self.end_boost("load ended")

    def end_boost(self, reason: str) -> None:
        """Go back to the base profile if the boost is on.

        Parameters
        ----------
        reason
            Why, for the log.
        """
        if self.boosted:
            self.boosted = False
            switch(BOOST_PROFILE, BASE_PROFILE, reason)


app = typer.Typer(add_completion=False)
"""The `power-boost` command."""


@app.command()
def main(
    busy: Annotated[
        float, typer.Option(min=1, max=100, help="CPU use (%, all cores) that starts a boost.")
    ] = BUSY_PERCENT,
    calm: Annotated[
        float, typer.Option(min=1, max=100, help="CPU use (%) below which it ends; under --busy.")
    ] = CALM_PERCENT,
) -> None:
    """Performance power profile while the CPU is under sustained load.

    Runs until stopped, normally as a systemd user service. Needs TLP with
    its profile daemon (tlp-pd). Boosts only on AC and only from the
    balanced profile.
    """
    boost = PowerBoost(LoadDetector(busy, calm))
    # systemd stops a service with SIGTERM; exit normally, so `finally` runs.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    stat = Path("/proc/stat")
    idle, total = cpu_times(stat.read_text())
    try:
        while True:
            time.sleep(INTERVAL_S)
            last_idle, last_total = idle, total
            idle, total = cpu_times(stat.read_text())
            usage = 100 * (1 - (idle - last_idle) / max(total - last_total, 1))
            boost.step(usage, on_ac())
    finally:
        if on_ac():
            boost.end_boost("stopping")

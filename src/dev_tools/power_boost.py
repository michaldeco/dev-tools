"""Performance power profile while the CPU is under sustained load (Linux, TLP).

TLP picks the base profile from the power source; this adds a boost on top.
Setup, behaviour and the reasons for its limits: docs/power-boost.md.
"""

import os
import signal
import subprocess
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
BATTERY_PROFILE = "power-saver"
BOOST_PROFILE = "performance"

CONFIRM_SECONDS = 5
"""How long TLP may take to apply a profile (in the background, usually 1-2 s)."""

RETRY_SECONDS = 30
"""Pause before trying again to end a boost, when TLP refused or a job still
holds a profile. Every try starts Python processes (tlpctl), and a job can run
for hours."""

STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
"""From systemd, Ctrl+C, and a closed terminal."""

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
            True if a load has just started.
        """
        changing = usage < self.calm if self.loaded else usage >= self.busy
        self.streak_s = self.streak_s + INTERVAL_S if changing else 0
        if self.streak_s < (CALM_SECONDS if self.loaded else BUSY_SECONDS):
            return False
        self.loaded = not self.loaded
        self.streak_s = 0
        return self.loaded


def on_ac() -> bool:
    """Whether the charger is connected.

    Returns
    -------
    bool
        The state of the first "Mains" supply; False if there is none.
        Laptops that report a USB-C charger only as "USB" aren't supported.
    """
    for supply in POWER_SUPPLIES.iterdir():
        try:
            if (supply / "type").read_text().strip() == "Mains":
                return (supply / "online").read_text().strip() == "1"
        except OSError:  # unplugged since it was listed, e.g. a wireless mouse
            continue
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


def tlpctl(*args: str) -> str | None:
    """Run a tlpctl command.

    Parameters
    ----------
    *args
        The command and its arguments.

    Returns
    -------
    str or None
        What it printed; None if it failed, with the reason in the log.
    """
    command = ["tlpctl", *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        details = (getattr(error, "stderr", None) or "").strip()
        print(f"{error} {details}", flush=True)
        return None
    return result.stdout.strip()


def set_profile(profile: str, reason: str) -> bool:
    """Set the power profile and wait until it is active.

    Sets the profile instead of holding it (`tlpctl launch`): when a hold
    ends, TLP goes back to the last profile set by hand, which can be the
    wrong one after the charger was plugged in or out (TLP 1.11, 2026-12-24).

    Parameters
    ----------
    profile
        The profile to set.
    reason
        Why, for the log.

    Returns
    -------
    bool
        Whether the profile is now active.
    """
    done = False
    if tlpctl("set", profile) is not None:
        for _ in range(CONFIRM_SECONDS):
            time.sleep(1)
            if tlpctl("get") == profile:
                done = True
                break
    print(f"{reason}: {profile} {'is on' if done else 'could not be set'}", flush=True)
    return done


def default_marker() -> Path:
    """Where the marker of a running boost is kept.

    Returns
    -------
    Path
        A file in the user's state folder, which outlives a logout.
    """
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(state) / "power-boost" / "boosted"


class PowerBoost:
    """Switches the profile when a load starts or ends.

    Parameters
    ----------
    detector
        Decides what counts as a load.
    marker
        A file that exists from just before performance is turned on here
        until it is confirmed to be off again. It tells this boost from a
        performance profile picked by hand, also after a crash or a logout
        (when TLP refuses the switch back): the next run finishes the job.

    Attributes
    ----------
    retry_in_s
        Seconds left before the next try to end a boost.
    """

    def __init__(self, detector: LoadDetector, marker: Path) -> None:
        self.detector = detector
        self.marker = marker
        self.retry_in_s = 0

    def step(self, usage: float, charging: bool) -> None:
        """React to the last interval.

        Parameters
        ----------
        usage
            Average CPU use over the interval, in percent.
        charging
            Whether the charger is connected.
        """
        if not charging:
            self.detector.reset()
        elif self.detector.update(usage):
            self.start()
        # Not only at the moment a load ends: a failed switch is retried.
        if self.detector.loaded:
            self.retry_in_s = 0
        elif self.retry_in_s > 0:
            self.retry_in_s -= INTERVAL_S
        else:
            self.end(charging)

    def start(self) -> None:
        """Turn performance on, unless the profile was picked by hand or by a job."""
        if self.marker.exists():
            return  # the last boost could not be ended yet, so it goes on
        if tlpctl("get") != BASE_PROFILE or tlpctl("list-holds") != "":
            print("sustained load: not in plain balanced, leaving it alone", flush=True)
            return
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.touch()
        set_profile(BOOST_PROFILE, "sustained load")

    def end(self, charging: bool, stopping: bool = False) -> None:
        """End the boost, if one is on; the marker stays if that fails.

        Parameters
        ----------
        charging
            Whether the charger is connected.
        stopping
            Whether this is the last chance. Otherwise a profile held by a
            running job (`tlpctl launch`) is waited for, because setting a
            profile cancels all holds.
        """
        if not self.marker.exists():
            return
        self.retry_in_s = RETRY_SECONDS
        if not stopping and tlpctl("list-holds") != "":
            return
        current = tlpctl("get")
        if current is None:
            return
        if current == BOOST_PROFILE:
            target = BASE_PROFILE if charging else BATTERY_PROFILE
        else:
            # Already switched, by hand or by TLP after the charger changed.
            # TLP's own switch leaves performance remembered as set by hand,
            # and TLP would return to it after the next hold. Setting the
            # active profile again replaces that memory.
            target = current
        if set_profile(target, "stopping" if stopping else "boost over"):
            self.marker.unlink()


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
    """  # noqa: DOC501 - this text is the --help output
    if calm >= busy:
        raise typer.BadParameter(f"--calm ({calm:g}) must be lower than --busy ({busy:g}).")
    # Blocked signals wait until sigtimedwait asks for them, so a stop never
    # lands in the middle of a switch.
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
    boost = PowerBoost(LoadDetector(busy, calm), default_marker())
    stat = Path("/proc/stat")
    idle, total = cpu_times(stat.read_text())
    try:
        while signal.sigtimedwait(STOP_SIGNALS, INTERVAL_S) is None:
            last_idle, last_total = idle, total
            idle, total = cpu_times(stat.read_text())
            usage = 100 * (1 - (idle - last_idle) / max(total - last_total, 1))
            boost.step(usage, on_ac())
    finally:
        boost.end(on_ac(), stopping=True)

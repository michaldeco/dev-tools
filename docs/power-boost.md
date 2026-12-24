# power-boost

Switches a Linux laptop to the performance power profile while the CPU is
under sustained load, and back to balanced afterwards. Optional, and not in
use on my laptop at the moment (see [Is it worth it?](#is-it-worth-it)).

## How it works

[TLP](https://linrunner.de/tlp) sets the base profile when the charger is
plugged in or out. It can't react to load, so `power-boost` adds that:

| Situation                           | Profile                      |
| ----------------------------------- | ---------------------------- |
| On battery                          | power-saver, even under load |
| On AC                               | balanced                     |
| On AC, CPU at 40 % or more for 15 s | performance                  |
| Then CPU below 20 % for 60 s        | balanced again               |

Every 5 seconds it compares the CPU counters in `/proc/stat` with the last
ones, which gives the average use of all cores over those 5 seconds. It calls
`tlpctl` only to start a boost, or to end one (every 30 seconds until that
works). No root rights are needed: TLP lets the logged-in user change the
profile, as the desktop's power menu does.

While a boost is on, the file `~/.local/state/power-boost/boosted` exists. It
is removed only when performance is confirmed to be off again, so a boost left
on by a crash or a logout is ended by the next run.

A job started with `tlpctl launch` keeps its profile: `power-boost` waits for
it to finish before ending a boost, and doesn't start one meanwhile. Only
stopping `power-boost` during a boost cancels it.

## Setup

Needs TLP 1.11 with its profile daemon (`tlp-pd`), and systemd.

1. Set the base profiles in `/etc/tlp.d/10-profiles.conf`, then run
   `sudo tlp start`:

   ```sh
   TLP_PROFILE_AC=BAL
   TLP_PROFILE_BAT=SAV
   # 1 = always switch. The default (2) would keep performance on battery
   # if the charger is unplugged during a boost.
   TLP_AUTO_SWITCH=1
   ```

   This part is useful without `power-boost` too. Check that
   `/etc/tlp.conf`, which overrides `/etc/tlp.d/`, has no active
   `PLATFORM_PROFILE_ON_AC=balanced`: TLP 1.11 applies it to the performance
   profile, which then stays slower than it could be.

2. Install the command (to `~/.local/bin`) and, from a clone of this
   repository, the service:

   ```sh
   uv tool install git+https://github.com/michaldeco/dev-tools
   mkdir -p ~/.config/systemd/user
   cp systemd/power-boost.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now power-boost
   ```

   `uv tool install` builds the package in an environment of its own and links
   its commands, named in `[project.scripts]` in `pyproject.toml`, into
   `~/.local/bin`. So `~/.local/bin/power-boost` runs that installed copy, not
   the clone: after a change in the repository, run
   `uv tool upgrade dev-tools` and restart the service.

## Usage

```sh
journalctl --user -u power-boost           # when it switched, and why
systemctl --user disable --now power-boost # turn it off
tlpctl get                                 # the active profile
```

To change the limits, run `systemctl --user edit power-boost` and restart it:

```ini
[Service]
ExecStart=
ExecStart=%h/.local/bin/power-boost --busy 25 --calm 10
```

`--calm` must be below the CPU use of the job, or the boost ends while the job
still runs. The command refuses a `--calm` that isn't lower than `--busy`.

To try it without the service, run `power-boost` in a terminal; Ctrl+C stops
it and ends a boost.

## Is it worth it?

The cost is small. Measured on 2026-12-24 on a 16-core laptop: about 24 MB of
memory, and about 1 ms of CPU time per check (0.02 % of one core; measured on
the plain script this command was made from, which did the same check).

The gain is not measured. Balanced can already use the CPU's full turbo;
performance is more eager to use it and may allow more power for longer. So
it can pay off for CPU-heavy jobs that run for minutes, not for short ones,
ones on a few cores, or ones on the GPU. For an occasional heavy job,
`tlpctl launch <command>` is simpler.

## Alternatives

Searched on 2026-12-24, after this was written. No popular tool found that
switches TLP's profile by load; TLP itself
[leaves it out on purpose](https://linrunner.de/tlp/introduction.html).

- **`tlpctl launch <command>`**, part of TLP: performance while one command
  runs. The simple first choice.
- **[auto-cpufreq](https://github.com/AdnanHodzic/auto-cpufreq)**: popular and
  active; adjusts turbo and CPU frequency to the load. It replaces TLP: the two
  [shouldn't be combined](https://linrunner.de/tlp/faq/conflicts.html). Look
  here first if TLP is ever dropped.
- **[GameMode](https://github.com/FeralInteractive/gamemode)**: popular; for
  programs started through it, not by load. Much like `tlpctl launch`.
- **[tlp-psd](https://github.com/Mylinde/easyTLP)**: switches profiles by load,
  but needs a fork of TLP by one author and runs only on battery.
- **[powerplan](https://github.com/Haptein/powerplan)**: switching by load is
  marked as unfinished; last updated in 2024.

## Deliberate limits

Decided 2026-12-24:

- **Switched off by default.** One less moving part while the gain is unknown.
  Next step if the need appears: time the same long job in both profiles.
- **Only on AC**, so battery life is never traded for speed.
- **Only from balanced**, so a profile picked by hand is left alone. Switching
  away by hand during a load also sticks, until the next load.
- **CPU only.** Asking the NVIDIA GPU for its load every few seconds could keep
  it from sleeping. For GPU jobs use `tlpctl launch`.
- **All cores together**, so a job on one or two cores of 16 doesn't count.
  Lower both `--busy` and `--calm` if it should: one busy core of 16 is about
  6 %, so for example `--busy 5 --calm 3`.
- **Written for my laptop**, where a USB-C charger also shows up as a "Mains"
  supply. On a laptop that reports it only as "USB", the boost never starts.
- **Performance picked by hand during a boost ends with it.** The profile looks
  the same as the boost's own, so the two can't be told apart.

# Android music-server operations

These are the Termux-side scripts for the Navidrome deployment described in
the [project README](../README.md). They manage the existing Debian container,
not the installation of Android, Debian, or Navidrome itself.

The repository uses example configuration rather than committing a particular
phone's storage identifier. The scripts retain the original runtime paths and
availability CSV schema so the existing statistics tool can read historical
measurements without conversion.

## Files

| Repository file | Installed location in Termux |
|---|---|
| `scripts/start-music-server.sh` | `~/.termux/boot/start-music-server.sh` |
| `scripts/stop-music-server.sh` | `~/bin/stop-music-server.sh` |
| `scripts/monitor-music-server.sh` | `~/bin/monitor-music-server.sh` |
| `lib/common.sh` | `~/.local/lib/music-server/common.sh` |
| `config/music-server.example.conf` | `~/.config/music-server/server.conf` (edited locally) |
| `config/logrotate.conf.example` | `~/.config/logrotate.conf` (rendered locally) |
| `tests/test_scripts.py` | Not installed on Android; offline regression tests |

## Prerequisites

- Termux, Termux:Boot and Termux:API apps from compatible distribution sources.
  Open the companion apps as needed and grant the requested permissions.
- Termux command-line packages: Bash, coreutils, procps, util-linux (for
  `flock`), curl, proot-distro, termux-api, logrotate.
- Debian container named `debian`, with Navidrome installed at
  `/usr/local/bin/navidrome` and configured at
  `/etc/navidrome/navidrome.toml`, as described in the main README.
- An accessible microSD card containing a `Music` directory. Its root on
  Android will be mapped to `/media/microsd` inside Debian.
- Android storage permission for Termux. If needed, use
  `termux-setup-storage` in Termux and grant the permission. Verify access
  separately; root inside PRoot does not override Android permissions.
- Unrestricted battery usage where available, including Termux and its
  companion apps. Configure the Android Tailscale app independently.
  Unlock the phone once after a reboot.

The port in the local script configuration must match the Navidrome
configuration. Port 4533 is the existing default. These scripts assume an
HTTP endpoint, not independently configured TLS.

## Offline verification on Linux

From the repository root:

```bash
python3 -m unittest discover -s server/tests -v
```

The standard-library tests require Linux, Bash, flock, and standard command
line utilities. They create temporary directories and mock the Android,
network, and PRoot service commands. These tests do **not** operate the phone,
test a real Debian startup, or send a signal to a live Navidrome process.

## Installation on a new deployment

For an existing running deployment, follow the migration precautions below
before using these instructions.

Copy this `server/` directory onto the phone. For example, from a connected
computer where ADB is already authorized (use a new destination):

```bash
adb push server /sdcard/Download/music-server-deployment
```

In Termux, check that the copied files are available and define the source:

```bash
src="$HOME/storage/downloads/music-server-deployment"
ls "$src/scripts" "$src/config" "$src/lib"
```

If the Downloads link is absent, use the actual accessible path instead.

Create the directories and install the shared helper and local configuration.

```bash
install -d -m 700 "$HOME/.config/music-server" \
    "$HOME/.local/lib/music-server" "$HOME/.local/state" \
    "$HOME/.termux/boot" "$HOME/bin"

install -m 600 "$src/lib/common.sh" \
    "$HOME/.local/lib/music-server/common.sh"

# Only create the local configuration if it does not already exist.
if [ ! -e "$HOME/.config/music-server/server.conf" ]; then
    install -m 600 "$src/config/music-server.example.conf" \
        "$HOME/.config/music-server/server.conf"
fi
nano "$HOME/.config/music-server/server.conf"
```

Replace `YOUR-SDCARD-ID` with the actual card identifier. Do not include
`/Music` in `SDCARD_ROOT`. Set `SERVER_PORT` to match Navidrome.
The file is **sourced as Bash code**; use only trusted variable assignments.

Verify the resolved values without starting Navidrome:

```bash
(
    source "$HOME/.local/lib/music-server/common.sh" || exit 1
    printf 'Music: %s\nBind: %s\nURL: %s\n' \
        "$MUSIC_PATH" "$BIND_SPEC" "$SERVER_URL"
    ls -ld "$MUSIC_PATH"
)
```

If this fails, resolve the configuration or Android storage problem first.

For a new installation, render the logrotate configuration. The standard
Termux home path has no spaces or special sed replacement characters.
On an existing installation, keep the current logrotate configuration until
you have compared and backed it up.

```bash
if [ ! -e "$HOME/.config/logrotate.conf" ]; then
    (umask 077; sed "s|@TERMUX_HOME@|$HOME|g" \
        "$src/config/logrotate.conf.example" \
        > "$HOME/.config/logrotate.conf")
fi

logrotate -d -s "$HOME/.local/state/logrotate.status" \
    "$HOME/.config/logrotate.conf"
```

Validate and install the scripts. Do not continue if a syntax check fails.

```bash
(
    for script in "$src"/scripts/*.sh "$src"/lib/*.sh; do
        bash -n "$script" || exit 1
    done

    install -m 700 "$src/scripts/start-music-server.sh" \
        "$HOME/.termux/boot/start-music-server.sh" &&
    install -m 700 "$src/scripts/stop-music-server.sh" \
        "$HOME/bin/stop-music-server.sh" &&
    install -m 700 "$src/scripts/monitor-music-server.sh" \
        "$HOME/bin/monitor-music-server.sh"
)
```

Keep backups, helpers, and non-boot scripts outside `~/.termux/boot/`.
Termux:Boot may execute additional files in that directory.

Stop any manually launched instance using its original terminal before
starting the managed server. Then start the service:

```bash
"$HOME/.termux/boot/start-music-server.sh" --resume
tail -n 25 "$HOME/navidrome-boot.log"
curl --max-time 5 -sS -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
```

Adjust the example URL if using a non-default port. HTTP 302 is normal for
the Navidrome root endpoint.

Run a monitoring check and verify that the measurement was recorded:

```bash
"$HOME/bin/monitor-music-server.sh"
tail -n 20 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

Schedule periodic checks (the known working registration for this project):

```bash
termux-job-scheduler \
    --script "$HOME/bin/monitor-music-server.sh" \
    --job-id 4533 \
    --period-ms 900000 \
    --persisted true

termux-job-scheduler --pending
```

The 15-minute period is a request to Android, not a deadline.
The default battery and network constraints remain enabled as in the
original deployment. Doze and other Android restrictions can delay checks.

Verify actual playback from another tailnet device, then test a controlled
reboot and first unlock. Inspect the new startup and monitor entries.

## Migration of an existing deployment

Do not overwrite a working boot script while the service or watchdog is
active. First back up the three deployed scripts and their existing local
configuration to a directory **outside** the boot directory. Preserve the
Navidrome data directory and historical CSV.

1. Copy the repository files to a staging directory and validate them.
2. Use the existing stop script to enter maintenance mode and stop the
   server gracefully. Confirm that the local endpoint is unavailable.
3. Temporarily pause the monitoring job using the installed
   `termux-job-scheduler --help` syntax, and ensure no monitoring check is
   still running. Keep maintenance mode enabled.
4. Install the helper, local configuration and scripts as above.
5. Check that the SD-card path and Navidrome port match the old deployment.
   Retain the existing logrotate configuration unless intentionally changing it.
6. Resume explicitly, validate playback and one monitoring measurement,
   and restore the persisted monitoring job.
7. Test a controlled unexpected service stop, recovery, maintenance mode,
   and reboot before declaring the migration verified.

If a test fails, preserve the logs and maintenance mode; restore the backed-up
scripts before resuming the original deployment. Do not delete the database,
the CSV, or the lock files as a routine troubleshooting step.

## Operating the service

| Command (Termux) | Effect |
|---|---|
| `~/.termux/boot/start-music-server.sh` | Normal boot-style start, respects maintenance |
| `~/.termux/boot/start-music-server.sh --resume` | Explicitly clears maintenance and requests startup |
| `~/bin/stop-music-server.sh` | Enables persistent maintenance mode and requests graceful shutdown |
| `~/bin/monitor-music-server.sh` | Performs a health check, may request recovery, records CSV and rotates logs |

The monitoring job invokes the start script with `--watchdog` only after a
second failed connection probe. It does not restart a server that returns
an HTTP error response, or forcibly kill a running but unresponsive launcher.
Automatic launch attempts are limited to one per hour, and maintenance mode
also inhibits boot-time startup. Exit code 75 means the operation was deferred
(for example because of a lock, maintenance or cooldown).

Do not use a broad `pkill -f navidrome` command: the PRoot launcher and its
child both contain the Navidrome command line.

## Logs and data

| Runtime file | Purpose |
|---|---|
| `~/navidrome.log` | Application output |
| `~/navidrome-boot.log` | Startup and recovery output |
| `~/monitor.log` | Periodic checks and recovery decisions |
| `~/.local/state/availability.csv` | Structured availability measurements |
| `~/navidrome.pid` | Recorded PRoot launcher PID |
| `~/.local/state/music-server.maintenance` | Persistent maintenance marker |
| `~/.local/state/music-server-last-recovery` | Last automatic launch-attempt timestamp |
| `~/.local/state/music-server-lifecycle.lock` | Start/stop coordination |
| `~/.local/state/music-server-monitor.lock` | Monitor coordination |

Typical diagnostic commands:

```bash
tail -n 30 "$HOME/navidrome-boot.log"
tail -n 50 "$HOME/navidrome.log"
tail -n 30 "$HOME/monitor.log"
tail -n 5 "$HOME/.local/state/availability.csv"
termux-job-scheduler --pending
df -h "$HOME"
pgrep -af navidrome
```

A local HTTP check is not an end-to-end remote streaming check.
Inspect Tailscale separately if local checks succeed but a remote client fails.

The CSV uses the existing nine columns. The
[reliability analytics application](../tools/music-server-stats/README.md)
can ingest the unchanged file. Do not commit real CSVs, logs, local
configuration, or device-specific identifiers. The CSV is not rotated by
logrotate; archive it separately if long-term storage becomes a concern.

## Verification status and limitations

The script versions in this directory are adapted from the working
Android deployment and pass offline regression tests. The refactored copies
still need live-device validation.

The watchdog cannot run if Android shuts down Termux and its scheduled jobs,
and it cannot detect all remote-network/streaming failures. A wake lock does
not guarantee process survival. Log rotation retains the original thresholds
and copytruncate behavior; threshold-triggered rotation and interaction with
live writers should be verified separately. Local monitoring is not a
substitute for independent external monitoring and remote notifications.

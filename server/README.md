# Android music-server operations

This guide covers deploying, operating and troubleshooting the Termux-side
scripts for the [personal music server](../README.md). Complete the
[initial setup](../docs/setup.md) first if Navidrome is not yet running. For an
existing managed server, use the update procedure below to preserve its
application data and operational state.

## Files

| Repository file | Installed location in Termux |
|---|---|
| `scripts/start-music-server.sh` | `~/.termux/boot/start-music-server.sh` |
| `scripts/stop-music-server.sh` | `~/bin/stop-music-server.sh` |
| `scripts/monitor-music-server.sh` | `~/bin/monitor-music-server.sh` |
| `lib/common.sh` | `~/.local/lib/music-server/common.sh` |
| `config/music-server.example.conf` | `~/.config/music-server/server.conf` (edited locally) |
| `config/logrotate.conf.example` | `~/.config/logrotate.conf` (rendered locally) |
| `config/healthchecks.conf.example` | `~/.config/music-server/healthchecks.conf` (optional, edited locally) |
| `scripts/sync-metrics.sh` | `~/bin/sync-metrics.sh` (optional) |
| `config/metrics-repository.example` | `~/.config/music-server/metrics-repository` (optional) |
| `tests/test_scripts.py`, `tests/test_sync_metrics.py` | Not installed on Android; offline regression tests |

## Prerequisites

- Termux, Termux:Boot and Termux:API apps from compatible distribution sources.
  Open the companion apps as needed and grant the requested permissions.
- Termux command-line packages: Bash, coreutils, procps, util-linux (for
  `flock`), curl, proot-distro, termux-api, logrotate, and nano (or another text
  editor).
- Debian container named `debian`, with Navidrome installed at
  `/usr/local/bin/navidrome` and configured at `/etc/navidrome/navidrome.toml`,
  as described in the [initial setup guide](../docs/setup.md).
- An accessible microSD card containing a `Music` directory. Its root on Android
  will be mapped to `/media/microsd` inside Debian.
- Android storage permission for Termux. If needed, use `termux-setup-storage`
  in Termux and grant the permission. Verify access separately; root inside
  PRoot does not override Android permissions.
- Unrestricted battery usage where available, including Termux and its companion
  apps. Configure the Android Tailscale app independently. Unlock the phone once
  after a reboot.

The port in the local script configuration must match the Navidrome
configuration. Port 4533 is the tested default. These scripts assume an HTTP
endpoint, not independently configured TLS. The installation examples assume the
standard Termux home directory.

## Offline verification on Linux

From the repository root:

```bash
python3 -m unittest discover -s server/tests -v
```

The standard-library tests require Linux, Python 3, Bash, Git, `flock`, and
standard command-line utilities. They create temporary directories and isolated
Git repositories, and mock the Android, network, and PRoot service commands.
These tests do **not** operate the phone, test a real Debian startup, send a
signal to a live Navidrome process, or contact the external monitoring provider.
They also run in a separate job in the
[repository CI workflow](../.github/workflows/python-tests.yml).

## Installation on a new deployment

For an existing running deployment, follow the
[update and rollback procedure](#updating-an-existing-deployment) before
installing anything.

### 1. Stage and verify repository files

On the computer (with Git and ADB installed), from the repository root, create a
TAR archive containing only the committed files in `server/`. Check that HEAD is
the revision you intend to deploy. Connect and authorize the Android device
using ADB.

```bash
git archive --format=tar \
    --output=/tmp/music-server-deployment.tar HEAD server/

tar -tf /tmp/music-server-deployment.tar
sha256sum /tmp/music-server-deployment.tar
adb devices
adb push /tmp/music-server-deployment.tar \
    /sdcard/Download/music-server-deployment.tar
```

In Termux, check the transferred archive's checksum against the workstation
output before extracting it.

```bash
archive="/sdcard/Download/music-server-deployment.tar"
sha256sum "$archive"
tar -tf "$archive"
```

Only continue if the checksums match and the contents are expected. Extract the
archive into a new private staging directory so files are not sourced or
executed directly from shared storage:

```bash
staging=$(mktemp -d "$HOME/music-server-staging.XXXXXXXX") &&
    tar -xf "$archive" -C "$staging" &&
    src="$staging/server"

ls "$src/scripts" "$src/config" "$src/lib"
```

Validate all shell files before installing or sourcing any of them:

```bash
(
    for script in "$src"/scripts/*.sh "$src"/lib/*.sh; do
        bash -n "$script" || exit 1
        echo "Syntax OK: $script"
    done
)
```

If any check fails, stop and resolve the problem before proceeding. Retain the
staging directory until deployment verification is complete.

### 2. Install the helper and configure the device

Create the directories and install the shared helper and local configuration in
Termux.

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
`/Music` in `SDCARD_ROOT`. Set `SERVER_PORT` to match Navidrome. The file is
**sourced as Bash code**; use only trusted variable assignments.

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

### 3. Configure log rotation

For a new installation, render the logrotate configuration. The standard Termux
home path has no spaces or special sed replacement characters. On an existing
installation, keep the current logrotate configuration until you have compared
and backed it up.

```bash
if [ ! -e "$HOME/.config/logrotate.conf" ]; then
    (umask 077; sed "s|@TERMUX_HOME@|$HOME|g" \
        "$src/config/logrotate.conf.example" \
        > "$HOME/.config/logrotate.conf")
fi

logrotate -d -s "$HOME/.local/state/logrotate.status" \
    "$HOME/.config/logrotate.conf"
```

### 4. Install the operational scripts

If updating an existing server, confirm that it is stopped and monitoring is
suspended as described below before replacing any installed script. Recheck the
staged shell files and install the scripts. Do not continue if a syntax check or
installation fails.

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

Compare the deployed scripts with the source files. A successful `cmp` produces
no output.

```bash
cmp "$src/scripts/start-music-server.sh" \
    "$HOME/.termux/boot/start-music-server.sh"
cmp "$src/scripts/stop-music-server.sh" \
    "$HOME/bin/stop-music-server.sh"
cmp "$src/scripts/monitor-music-server.sh" \
    "$HOME/bin/monitor-music-server.sh"
cmp "$src/lib/common.sh" \
    "$HOME/.local/lib/music-server/common.sh"
```

Keep backups, helpers, and non-boot scripts outside `~/.termux/boot/`.
Termux:Boot may execute additional files in that directory.

### 5. Start and verify the service

Stop any manually launched instance using its original terminal before starting
the managed server. Then request explicit startup (clearing maintenance mode if
present):

```bash
"$HOME/.termux/boot/start-music-server.sh" --resume
echo "Startup exit status: $?"
tail -n 25 "$HOME/navidrome-boot.log"
curl --max-time 5 -sS -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
```

Adjust the example URL if using a non-default port. A successful startup returns
exit code 0; HTTP `302` is normal for the tested Navidrome root endpoint. If
startup fails, inspect the logs before running the monitor or attempting another
launch.

Once startup and playback have been verified, run a monitoring check and verify
that a measurement was recorded:

```bash
"$HOME/bin/monitor-music-server.sh"
tail -n 20 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

### 6. Schedule monitoring

Register the periodic check on the phone:

```bash
termux-job-scheduler \
    --script "$HOME/bin/monitor-music-server.sh" \
    --job-id 4533 \
    --period-ms 900000 \
    --persisted true

termux-job-scheduler --pending
```

The requested 15-minute period is approximate, not a deadline. This registration
retains the default battery-not-low constraint and network setting (`any` in the
reference deployment). Doze and other Android restrictions can delay or prevent
checks.

Verify actual playback from another tailnet device, then test a controlled
reboot and first unlock. Without opening Termux or manually launching Navidrome
or the monitor, first check playback. Then inspect the startup log and verify
that a subsequent scheduled monitoring check recorded a new CSV entry.

## Updating an existing deployment

Use this procedure when replacing the managed scripts or shared helper. Do not
overwrite a working boot script while the service or watchdog is active.
Preserve the Navidrome data directory, music library, historical CSV and
operational state. This is a script/configuration rollback procedure, not a
complete recovery backup. For application data and private configuration, see
[manual backup and restoration](backup-restore.md).

### 1. Back up the current deployment

In Termux, create a new backup directory **outside** the boot directory. The
following commands assume the three deployed scripts and existing logrotate
configuration are present.

```bash
backup="$HOME/music-server-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup" &&
    cp -p "$HOME/.termux/boot/start-music-server.sh" \
          "$HOME/bin/stop-music-server.sh" \
          "$HOME/bin/monitor-music-server.sh" \
          "$HOME/.config/logrotate.conf" "$backup/"
```

If the shared helper and local server configuration have already been installed,
back them up as well. If optional external reporting is enabled, protect its
existing configuration; do not copy it to shared storage or include it in
unprotected archives.

```bash
if [ -f "$HOME/.local/lib/music-server/common.sh" ]; then
    cp -p "$HOME/.local/lib/music-server/common.sh" "$backup/"
fi
if [ -f "$HOME/.config/music-server/server.conf" ]; then
    cp -p "$HOME/.config/music-server/server.conf" "$backup/"
fi
```

Verify the backup and record its location. Do not proceed if any required backup
failed.

```bash
ls -lh "$backup"

(
    cd "$backup" || exit 1
    sha256sum *.sh *.conf > SHA256SUMS &&
        sha256sum -c SHA256SUMS
)
```

Stage and validate the repository files using
[installation step 1](#1-stage-and-verify-repository-files). This can be done
without interrupting playback.

### 2. Suspend monitoring and stop the server

Cancel only the monitoring job for this server and verify that job 4533 is no
longer pending. **This disables scheduled monitoring and automatic recovery
until the job is re-registered.** Run it only during an intended deployment
update.

```bash
termux-job-scheduler --cancel --job-id 4533
termux-job-scheduler --pending
```

If optional external reporting is enabled, pause its checks in the dashboard for
extended work that interrupts monitoring and resume them after verification.

Check the two locks before continuing. Wait and investigate rather than deleting
a lock file if either is held.

```bash
flock -n "$HOME/.local/state/music-server-monitor.lock" \
    echo "Monitoring lock available"
flock -n "$HOME/.local/state/music-server-lifecycle.lock" \
    echo "Lifecycle lock available"
```

Then use the existing stop script to enable maintenance mode and shut down
gracefully:

```bash
"$HOME/bin/stop-music-server.sh"
cat "$HOME/.local/state/music-server.maintenance"
pgrep -af navidrome
curl --max-time 5 -s -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
```

The maintenance marker must exist, Navidrome must be stopped, and the HTTP
status should be `000` (adjust the port if necessary). Confirm that the launcher
PID file is gone. If shutdown fails, investigate before installing anything.

### 3. Install, resume and validate

1. Install the shared helper, local configuration and operational scripts using
   installation steps 2–4 above. Keep maintenance mode enabled during
   installation.
2. Ensure the microSD path and Navidrome port match the old deployment. Retain
   the existing logrotate configuration unless intentionally changing it.
3. Resume explicitly, verify startup and playback, and run a monitoring check.
   Confirm the original availability CSV header is unchanged and that a new
   measurement was appended.
4. Restore the persisted monitoring job using installation step 6.
5. Resume any paused external checks and verify accepted signals. When
   appropriate for the change, test maintenance, controlled service termination,
   scheduled recovery and reboot behavior.

If a test fails, preserve the logs, keep or re-enter maintenance mode, and
suspend scheduled monitoring before restoring backed-up scripts and
configuration to their original locations. Restore their original permissions
and verify their syntax, then resume explicitly and re-register the job. Ensure
no partially started instance is running before resuming the original
deployment. Do not delete the database, the CSV, or the lock files as a routine
troubleshooting step.

## Operating the service

| Command (Termux) | Effect |
|---|---|
| `~/.termux/boot/start-music-server.sh` | Normal boot-style start, respects maintenance |
| `~/.termux/boot/start-music-server.sh --resume` | Explicitly clears maintenance and requests startup |
| `~/bin/stop-music-server.sh` | Enables persistent maintenance mode and requests graceful shutdown |
| `~/bin/monitor-music-server.sh` | Performs a health check, may request recovery, records CSV, rotates logs and optionally sends external checks |

The monitor checks the music directory, expected launcher and Navidrome child,
local HTTP endpoint and storage usage. It logs warnings at 90% used and critical
storage messages at 95%. Storage and process checks are diagnostic; they are not
independent triggers for remote email alerts.

The monitoring job invokes the start script with `--watchdog` only when the
music directory is available, maintenance is off and a second connection probe
confirms no response (HTTP `000` or absent status). It does not restart a server
that returns an HTTP error response, or forcibly kill a running but unresponsive
launcher. Automatic watchdog launch attempts are limited to one per hour;
ordinary boot-time startup and explicit resume are not subject to that cooldown.
Maintenance mode also inhibits ordinary boot-time startup. Startup exit code 75
means the request was deferred because of lifecycle lock contention, maintenance
mode or cooldown. An overlapping monitor invocation exits without recording an
additional measurement.

Do not use a broad `pkill -f navidrome` command: the PRoot launcher and its
child both contain the Navidrome command line.

## Optional external monitoring and email alerts

The monitoring script can send two independent checks to
[Healthchecks.io](https://healthchecks.io/) after its existing local monitoring,
recovery, CSV recording and log rotation work. This feature is disabled by
default; no new local daemon, email-sending credentials, public ports or access
to Navidrome are required. The hosted service delivers its own email
notifications.

### Check configuration

Create a project in Healthchecks.io and configure the email integration. Use two
separate UUID-based checks with the following simple schedules. The check names
explain their meaning rather than claiming continuous playback availability.

| Check name | Period | Grace time |
|---|---:|---:|
| Monitoring heartbeat | 15 minutes | 105 minutes |
| Navidrome expected health (maintenance OK) | 15 minutes | 105 minutes |

A missing signal is normally reported two hours after the last successful
signal. The extended grace time accommodates delays observed in Android
JobScheduler execution without treating every delayed monitoring check as a
service outage.

An explicit failure signal is not subject to this missing-signal timeout. If
monitoring executes and Navidrome remains unavailable after any attempted
recovery, the monitor reports the failure directly.

The grace time affects external notifications only. It does not change the local
monitoring period, recovery behavior, or the 45-minute default monitoring-gap
threshold used by the reliability analytics application.

The heartbeat means the monitor reached its reporting step, not that every local
diagnostic succeeded. The Navidrome check evaluates the **final** local HTTP
observation outside maintenance, including after any recovery attempt. HTTP 2xx
or 3xx is accepted; other or absent statuses send a failure signal. An
automatically recovered or transient failure therefore does not generate a
service-down alert. The raw details remain in the local log and CSV.

If maintenance is observed at either end of a check, or the maintenance marker
is present when reporting, the Navidrome policy reports success: the stopped
service is an expected operating state. This may produce a restoration email
when entering maintenance after an outage; it does not mean playback has
resumed. The heartbeat continues during maintenance. Both checks can alert if
the phone stops reporting.

### Enable on the phone

The installed monitor must include external reporting support. If installing or
updating scripts, follow the deployment or update procedure above. If the
current monitor already supports reporting, adding the configuration is
sufficient; the file is read during each check. Do not copy actual ping URLs
into the repository or shared storage.

In Termux, with `src` referring to the private staged `server/` directory,
create the optional configuration:

```bash
if [ ! -e "$HOME/.config/music-server/healthchecks.conf" ]; then
    install -m 600 "$src/config/healthchecks.conf.example" \
        "$HOME/.config/music-server/healthchecks.conf"
fi

chmod 600 "$HOME/.config/music-server/healthchecks.conf"
nano "$HOME/.config/music-server/healthchecks.conf"
```

Paste each check's complete HTTPS UUID ping URL after its respective equals
sign. This is a data file, not a shell script. Do not add quotes or spaces
around the assignment; leave a value blank to disable that check. Only blank
lines, comments starting with `#`, and the two named settings are supported.

```text
HEARTBEAT_URL=https://hc-ping.com/YOUR-HEARTBEAT-UUID
NAVIDROME_URL=https://hc-ping.com/YOUR-NAVIDROME-UUID
```

These are placeholders, not actual credentials. Use the lowercase UUID URLs
provided by the dashboard, not project-wide ping keys. The file must be a
regular, non-symlink file owned by the Termux user with mode 600 (or 400). Do
not share its contents, commit it, store it on shared storage, or include it in
unprotected backups.

Run a manual monitoring check, inspect the latest local logs and confirm both
entries in the dashboard:

```bash
"$HOME/bin/monitor-music-server.sh"
tail -n 15 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

With a healthy server and two configured checks, expect
`Healthchecks monitor heartbeat signal accepted.` and
`Healthchecks Navidrome policy (healthy) signal accepted.` in the monitor log.
Confirm actual email delivery independently, using a disposable test check or a
controlled test; acceptance of a ping does not guarantee delivery of an email.
Keep test incidents separate from real outages.

### Security, failure handling and disabling

Signals are empty HTTPS POST requests to the configured per-check URLs; only
success/failure, timing and ordinary connection metadata are conveyed. The URLs
are handed to curl through standard input rather than command-line arguments.
Curl's default configuration file is ignored, certificate verification remains
enabled, and redirects are not followed. Each attempt is bounded by an
eight-second timeout; failed attempts log a generic warning and do not change
recovery decisions, the availability CSV or local monitoring results. No
response body or credential is printed in the log. Local operation does not
require the external service.

A valid ping URL can be used to spoof monitoring signals, so treat both URLs as
secrets. If leaked, delete/recreate the affected UUID-based check and replace
its URL locally. See
[the Healthchecks ping API](https://healthchecks.io/docs/http_api/) and
[privacy policy](https://healthchecks.io/privacy/).

For extended planned work during which the monitor itself will not execute,
pause the external checks in the dashboard. To disable external reporting
permanently, pause or delete the checks in the dashboard and remove the private
configuration file (or empty both settings). The local monitor, recovery and
existing statistics continue to work unchanged. Only the blank configuration
template belongs in the repository.

This is not an end-to-end remote access test. Tailscale failures, login problems
and audio streaming failures can occur even when both checks are up. The hosted
monitoring and email delivery service can also fail independently.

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

A local HTTP check is not an end-to-end remote streaming check. Inspect
Tailscale separately if local checks succeed but a remote client fails. The logs
and CSV may also include deliberate recovery tests, which should be
distinguished from unexpected outages when interpreting reliability statistics.

The CSV uses the existing nine columns. The
[reliability analytics application](../tools/music-server-stats/README.md) can
ingest the unchanged file. Do not commit real CSVs, logs, local configuration,
or device-specific identifiers.

### Log rotation

The monitor runs logrotate after recording each check. The template retains
three archived logs per file, skips empty or missing logs, and compresses
archives. Navidrome's log uses `copytruncate` with compression delayed until the
next rotation so the running service can continue writing to the original file.

| File | Rotation threshold |
|---|---:|
| `~/navidrome.log` | 1 MiB |
| `~/navidrome-boot.log` | 256 KiB |
| `~/monitor.log` | 256 KiB |

The thresholds are evaluated when the monitor runs, not strict size limits.
Inspect the configuration without modifying logs:

```bash
logrotate -d -s "$HOME/.local/state/logrotate.status" \
    "$HOME/.config/logrotate.conf"
```

Controlled tests on the reference phone using logrotate 3.22.0 and isolated
synthetic log files verified that files below the thresholds are not rotated,
that four successive above-threshold rotations retain three archives per log,
that compression and delayed compression work, and that compressed archives pass
integrity checks. A separate open-file-descriptor test verified that
`copytruncate` preserved the inode and accepted writes after rotation.
Production logs were not used for these tests. Avoid forcing rotation of the
live logs merely to check the configuration. The availability CSV is not rotated
by this configuration. `copytruncate` can lose writes made during the
copy/truncation window; retention thresholds are not a guarantee of lossless
logging.

### Exporting monitoring data

For offline analysis, copy a consistent snapshot in Termux while holding the
monitoring lock:

```bash
flock -w 20 "$HOME/.local/state/music-server-monitor.lock" \
    cp "$HOME/.local/state/availability.csv" \
       "$HOME/storage/downloads/music-server-availability.csv"
```

Termux needs shared-storage access. If the command fails, retry after the
current check finishes; do not assume the shared-storage copy was updated.

From the repository root on the workstation, with the intended device connected
and authorized through ADB:

```bash
adb pull /sdcard/Download/music-server-availability.csv \
    tools/music-server-stats/data/availability.real.csv
```

Verify the copy and remove the temporary shared-storage export when no longer
needed. Keep the original in Termux private storage and do not commit real
datasets to the public source repository. Continue with the
[analytics guide](../tools/music-server-stats/README.md).

For an optional automatic off-device CSV copy and daily graphical reports, see
the [private metrics synchronization guide](metrics-sync.md). This is separate
from the primary monitoring job and does not require stopping Navidrome.

## Troubleshooting

### Server unavailable

Start with read-only checks in Termux. Use the configured port if it differs
from 4533.

```bash
curl --max-time 5 -s -o /dev/null \
    -w 'HTTP status: %{http_code}\n' http://127.0.0.1:4533/
pgrep -af navidrome
tail -n 25 "$HOME/navidrome-boot.log"
tail -n 25 "$HOME/navidrome.log"
tail -n 20 "$HOME/monitor.log"
```

- HTTP `302` is the normal redirect from the tested root endpoint. If local HTTP
  is healthy but the client fails, check Tailscale on both devices, the
  configured server address, account and playback separately.
- HTTP `000` means no HTTP response was received. Inspect the maintenance
  marker, music storage, PRoot launcher and startup logs before requesting
  recovery.
- If the launcher exists but startup refuses a duplicate, investigate the
  existing service rather than deleting the PID file or killing all matching
  processes.
- If the server is intentionally stopped, leave maintenance enabled. Use
  `--resume` only when service should be restored.

### Music library inaccessible

With the local configuration installed, inspect the configured Android path and
corresponding bind mount:

```bash
(
    source "$HOME/.local/lib/music-server/common.sh" || exit 1
    ls -ld "$MUSIC_PATH"
    proot-distro login debian --bind="$BIND_SPEC" -- ls -ld /media/microsd/Music
)
```

Check the Android storage permission and whether the microSD is mounted. A
Debian session opened without the bind option may not see the music library.
Root inside PRoot does not bypass Android storage restrictions.

### Startup missing after reboot

- Unlock the phone once and confirm Termux:Boot has been installed, opened and
  granted the required permissions.
- Check the executable boot script and shared configuration; keep unrelated
  files outside `~/.termux/boot/`.
- Inspect `~/navidrome-boot.log` and the maintenance marker. Maintenance
  persists across reboot.
- If the local server responds but remote playback does not, check Tailscale's
  reconnection separately.
- If the monitor starts first, recovery may bring the service up before the boot
  script. The lifecycle lock and duplicate-instance checks protect against a
  second launch.

### Monitoring or email alerts missing

Check scheduling and the most recent records:

```bash
termux-job-scheduler --pending
tail -n 20 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

If job 4533 is absent, re-register it using [step 6](#6-schedule-monitoring)
when normal operation is intended. Confirm Termux:API works using
`termux-battery-status`. If the job is pending but no records appear, review
Android background restrictions and allow for scheduling delays.

If local checks run but signals are unconfirmed, check HTTPS connectivity, the
permissions and format of the private configuration file and the hosted check
dashboard. Do not print or paste the secret URLs into diagnostic output. If
signals are accepted but emails do not arrive, inspect the provider's
integration and email delivery. Use the optional external-monitoring guide to
verify the notification path.

## Validation and operational limits

The reference deployment has been verified on the Samsung Galaxy A12 running
Android 13:

- Normal startup, graceful shutdown, persistent maintenance and explicit resume.
- Scheduled automatic recovery following service termination; cooldown and
  duplicate-instance handling.
- CSV continuity and scheduled monitoring after reboot and first unlock.
- Optional heartbeat and Navidrome policy reporting during normal operation,
  maintenance and recovery, including after reboot.
- Email notification behavior using a disposable external check (failure,
  restoration and missing-signal alerts).
- Manual and autonomous private CSV synchronization, with successful hosted
  report generation and publication. See
  [metrics synchronization](metrics-sync.md).
- Controlled log rotation with synthetic files, including retention, compression
  and open-file-descriptor behavior.

The [manual backup and restoration guide](backup-restore.md) documents a
separate off-device recovery procedure. Its archive and CSV recovery logic has
been checked offline; an actual encrypted backup and complete Android
restoration remain unverified.

Offline regression tests exercise the script logic with simulated commands. A
completely fresh end-to-end installation on another device remains unverified. A
wake lock does not guarantee process survival; neither the watchdog nor local
HTTP probes guarantee remote playback. The hosted checks depend on scheduled
reporting and the provider, and are not independent probes of the music service.

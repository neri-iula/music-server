# Android music-server operations

These are the Termux-side scripts for the Navidrome deployment described in the [project README](../README.md). They manage an existing Debian container, not the installation of Android, Debian, or Navidrome itself.

The repository uses example configuration rather than committing a particular phone's storage identifier. The scripts retain the original runtime paths and availability CSV schema so the existing statistics tool can read historical measurements without conversion.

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
| `tests/test_scripts.py` | Not installed on Android; offline regression tests |

## Prerequisites

- Termux, Termux:Boot and Termux:API apps from compatible distribution sources. Open the companion apps as needed and grant the requested permissions.
- Termux command-line packages: Bash, coreutils, procps, util-linux (for `flock`), curl, proot-distro, termux-api, logrotate, and nano (or another text editor).
- Debian container named `debian`, with Navidrome installed at `/usr/local/bin/navidrome` and configured at `/etc/navidrome/navidrome.toml`, as described in the main README.
- An accessible microSD card containing a `Music` directory. Its root on Android will be mapped to `/media/microsd` inside Debian.
- Android storage permission for Termux. If needed, use `termux-setup-storage` in Termux and grant the permission. Verify access separately; root inside PRoot does not override Android permissions.
- Unrestricted battery usage where available, including Termux and its companion apps. Configure the Android Tailscale app independently. Unlock the phone once after a reboot.

The port in the local script configuration must match the Navidrome configuration. Port 4533 is the tested default. These scripts assume an HTTP endpoint, not independently configured TLS. The installation examples assume the standard Termux home directory. For the underlying Debian and Navidrome installation, follow the [main project README](../README.md#installation-and-configuration).

## Offline verification on Linux

From the repository root:

```bash
python3 -m unittest discover -s server/tests -v
```

The 36 standard-library tests require Linux, Python 3, Bash, `flock`, and standard command-line utilities. They create temporary directories and mock the Android, network, and PRoot service commands. These tests do **not** operate the phone, test a real Debian startup, or send a signal to a live Navidrome process. They also run in a separate job in the [repository CI workflow](../.github/workflows/python-tests.yml).

## Installation on a new deployment

For an existing running deployment, follow the migration precautions below before using these instructions.

### 1. Stage and verify repository files

On the computer, from the repository root, create a TAR archive containing only the committed files in `server/`. Check that HEAD is the revision you intend to deploy. Connect and authorize the Android device using ADB.

```bash
git archive --format=tar \
    --output=/tmp/music-server-deployment.tar HEAD server/

tar -tf /tmp/music-server-deployment.tar
sha256sum /tmp/music-server-deployment.tar
adb devices
adb push /tmp/music-server-deployment.tar \
    /sdcard/Download/music-server-deployment.tar
```

In Termux, check the transferred archive's checksum against the workstation output before extracting it.

```bash
archive="/sdcard/Download/music-server-deployment.tar"
sha256sum "$archive"
tar -tf "$archive"
```

Only continue if the checksums match and the contents are expected. Extract the archive into a new private staging directory so files are not sourced or executed directly from shared storage:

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

If any check fails, stop and resolve the problem before proceeding. Retain the staging directory until deployment verification is complete.

### 2. Install the helper and configure the device

Create the directories and install the shared helper and local configuration in Termux.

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

Replace `YOUR-SDCARD-ID` with the actual card identifier. Do not include `/Music` in `SDCARD_ROOT`. Set `SERVER_PORT` to match Navidrome. The file is **sourced as Bash code**; use only trusted variable assignments.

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

For a new installation, render the logrotate configuration. The standard Termux home path has no spaces or special sed replacement characters. On an existing installation, keep the current logrotate configuration until you have compared and backed it up.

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

If migrating an existing server, confirm that it is stopped and monitoring is suspended as described below before replacing any installed script. Recheck the staged shell files and install the scripts. Do not continue if a syntax check or installation fails.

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

Compare the deployed scripts with the source files. A successful `cmp` produces no output.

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

Keep backups, helpers, and non-boot scripts outside `~/.termux/boot/`. Termux:Boot may execute additional files in that directory.

### 5. Start and verify the service

Stop any manually launched instance using its original terminal before starting the managed server. Then request explicit startup (clearing maintenance mode if present):

```bash
"$HOME/.termux/boot/start-music-server.sh" --resume
echo "Startup exit status: $?"
tail -n 25 "$HOME/navidrome-boot.log"
curl --max-time 5 -sS -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
```

Adjust the example URL if using a non-default port. A successful startup returns exit code 0; HTTP `302` is normal for the tested Navidrome root endpoint. If startup fails, inspect the logs before running the monitor or attempting another launch.

Once startup and playback have been verified, run a monitoring check and verify that a measurement was recorded:

```bash
"$HOME/bin/monitor-music-server.sh"
tail -n 20 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

### 6. Schedule monitoring

Register the periodic check (the known working registration for this project):

```bash
termux-job-scheduler \
    --script "$HOME/bin/monitor-music-server.sh" \
    --job-id 4533 \
    --period-ms 900000 \
    --persisted true

termux-job-scheduler --pending
```

The requested 15-minute period is approximate, not a deadline. This registration retains the default battery-not-low and network settings of the tested deployment. Doze and other Android restrictions can delay or prevent checks.

Verify actual playback from another tailnet device, then test a controlled reboot and first unlock. Without opening Termux or manually launching Navidrome or the monitor, first check playback. Then inspect the startup log and verify that a subsequent scheduled monitoring check recorded a new CSV entry.

## Migration of an existing deployment

The migration procedure below applies to an existing deployment managed by the earlier versions of these scripts. Do not overwrite a working boot script while the service or watchdog is active. Preserve the Navidrome data directory, music library, historical CSV and operational state.

### 1. Back up the current deployment

In Termux, create a new backup directory **outside** the boot directory. The following commands assume the three deployed scripts and existing logrotate configuration are present.

```bash
backup="$HOME/music-server-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup" &&
    cp -p "$HOME/.termux/boot/start-music-server.sh" \
          "$HOME/bin/stop-music-server.sh" \
          "$HOME/bin/monitor-music-server.sh" \
          "$HOME/.config/logrotate.conf" "$backup/"
```

If the shared helper and local server configuration have already been installed, back them up as well:

```bash
if [ -f "$HOME/.local/lib/music-server/common.sh" ]; then
    cp -p "$HOME/.local/lib/music-server/common.sh" "$backup/"
fi
if [ -f "$HOME/.config/music-server/server.conf" ]; then
    cp -p "$HOME/.config/music-server/server.conf" "$backup/"
fi
```

Verify the backup and record its location. Do not proceed if any required backup failed.

```bash
ls -lh "$backup"

(
    cd "$backup" || exit 1
    sha256sum *.sh *.conf > SHA256SUMS &&
        sha256sum -c SHA256SUMS
)
```

Stage and validate the repository files using [installation step 1](#1-stage-and-verify-repository-files). This can be done without interrupting playback.

### 2. Suspend monitoring and stop the server

Cancel only the monitoring job for this server and verify that job 4533 is no longer pending:

```bash
termux-job-scheduler --cancel --job-id 4533
termux-job-scheduler --pending
```

The cancellation syntax was verified on the Galaxy A12. Check the two locks before continuing, and wait rather than deleting the lock files if either is held.

```bash
flock -n "$HOME/.local/state/music-server-monitor.lock" \
    echo "Monitoring lock available"
flock -n "$HOME/.local/state/music-server-lifecycle.lock" \
    echo "Lifecycle lock available"
```

Then use the existing stop script to enable maintenance mode and shut down gracefully:

```bash
"$HOME/bin/stop-music-server.sh"
cat "$HOME/.local/state/music-server.maintenance"
pgrep -af navidrome
curl --max-time 5 -s -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
```

The maintenance marker must exist, Navidrome must be stopped, and the HTTP status should be `000` (adjust the port if necessary). Confirm that the launcher PID file is gone. If shutdown fails, investigate before installing anything.

### 3. Install, resume and validate

1. Install the shared helper, local configuration and operational scripts using installation steps 2–4 above. Keep maintenance mode enabled during installation.
2. Ensure the microSD path and Navidrome port match the old deployment. Retain the existing logrotate configuration unless intentionally changing it.
3. Resume explicitly, verify startup and playback, and run a monitoring check. Confirm the original availability CSV header is unchanged and that a new measurement was appended.
4. Restore the persisted monitoring job using installation step 6.
5. Test maintenance mode, controlled unexpected service termination and scheduled recovery, then reboot and verify automatic startup and scheduled monitoring after unlock.

If a test fails, preserve the logs, keep or re-enter maintenance mode, and suspend scheduled monitoring before restoring backed-up scripts and configuration. Ensure no partially started instance is running before resuming the original deployment. Do not delete the database, the CSV, or the lock files as a routine troubleshooting step.

## Operating the service

| Command (Termux) | Effect |
|---|---|
| `~/.termux/boot/start-music-server.sh` | Normal boot-style start, respects maintenance |
| `~/.termux/boot/start-music-server.sh --resume` | Explicitly clears maintenance and requests startup |
| `~/bin/stop-music-server.sh` | Enables persistent maintenance mode and requests graceful shutdown |
| `~/bin/monitor-music-server.sh` | Performs a health check, may request recovery, records CSV, rotates logs and optionally sends external checks |

The monitoring job invokes the start script with `--watchdog` only after a second failed connection probe. It does not restart a server that returns an HTTP error response, or forcibly kill a running but unresponsive launcher. Automatic watchdog launch attempts are limited to one per hour; ordinary boot-time startup and explicit resume are not subject to that cooldown. Maintenance mode also inhibits ordinary boot-time startup. Startup exit code 75 means the request was deferred because of lifecycle lock contention, maintenance mode or cooldown. An overlapping monitor invocation exits without recording an additional measurement.

Do not use a broad `pkill -f navidrome` command: the PRoot launcher and its child both contain the Navidrome command line.

## Optional external monitoring and email alerts

The monitoring script can send two independent checks to [Healthchecks.io](https://healthchecks.io/) after its existing local monitoring, recovery, CSV recording and log rotation work. This feature is disabled by default; no new local daemon, email-sending credentials, public ports or access to Navidrome are required. The hosted service delivers its own email notifications.

### Check configuration

Create a project in Healthchecks.io and configure the email integration. Use two separate UUID-based checks with the following simple schedules. The check names explain their meaning rather than claiming continuous playback availability.

| Check name | Period | Grace time |
|---|---:|---:|
| A12 monitoring heartbeat | 15 minutes | 30 minutes |
| Navidrome expected health (maintenance OK) | 15 minutes | 30 minutes |

A missing signal is normally reported 45 minutes after the last timely success. Android scheduling is not exact, and the signal cannot identify why the device stopped reporting. Consider increasing the grace period if legitimate scheduling delays repeatedly cause alerts.

The heartbeat means the monitor reached its reporting step, not that every local diagnostic succeeded. The Navidrome check evaluates the **final** local HTTP observation outside maintenance, including after any recovery attempt. HTTP 2xx or 3xx is accepted; other or absent statuses send a failure signal. An automatically recovered or transient failure therefore does not generate a service-down alert. The raw details remain in the local log and CSV.

If maintenance is observed at either end of a check, or the maintenance marker is present when reporting, the Navidrome policy reports success: the stopped service is an expected operating state. This may produce a restoration email when entering maintenance after an outage; it does not mean playback has resumed. The heartbeat continues during maintenance. Both checks can alert if the entire A12 or its network becomes unreachable.

### Enable on the phone

Install the updated monitor using the deployment instructions above. For an existing installation, since only the monitoring script changes, cancel job 4533 and verify that the monitor lock is available before replacing it. Back up the current monitor outside the boot directory, verify the staged script and install it with mode 700; leave Navidrome running. The shared helper and boot/stop scripts are unchanged. Re-register job 4533 after verification. Do not copy the secrets file from elsewhere in the repository or to shared storage.

In Termux, with `src` referring to the private staged `server/` directory, create the optional configuration:

```bash
if [ ! -e "$HOME/.config/music-server/healthchecks.conf" ]; then
    install -m 600 "$src/config/healthchecks.conf.example" \
        "$HOME/.config/music-server/healthchecks.conf"
fi

chmod 600 "$HOME/.config/music-server/healthchecks.conf"
nano "$HOME/.config/music-server/healthchecks.conf"
```

Paste each check's complete HTTPS UUID ping URL after its respective equals sign. This is a data file, not a shell script. Do not add quotes or spaces around the assignment; leave a value blank to disable that check. Only blank lines, comments starting with `#`, and the two named settings are supported.

```text
HEARTBEAT_URL=https://hc-ping.com/YOUR-HEARTBEAT-UUID
NAVIDROME_URL=https://hc-ping.com/YOUR-NAVIDROME-UUID
```

These are placeholders, not actual credentials. Use the lowercase UUID URLs provided by the dashboard, not project-wide ping keys. The file must be a regular, non-symlink file owned by the Termux user with mode 600 (or 400). Do not share its contents, commit it, store it on shared storage, or include it in unprotected backups.

Run a manual monitoring check, inspect the latest local logs and confirm both entries in the dashboard:

```bash
"$HOME/bin/monitor-music-server.sh"
tail -n 15 "$HOME/monitor.log"
tail -n 3 "$HOME/.local/state/availability.csv"
```

With a healthy server and two configured checks, expect `Healthchecks monitor heartbeat signal accepted.` and `Healthchecks Navidrome policy (healthy) signal accepted.` in the monitor log. Confirm actual email delivery independently, using a disposable test check or a controlled test; acceptance of a ping does not guarantee delivery of an email. Keep test incidents separate from real outages.

### Security, failure handling and disabling

Signals are empty HTTPS POST requests to the configured per-check URLs; only success/failure, timing and ordinary connection metadata are conveyed. The URLs are handed to curl through standard input rather than command-line arguments. Curl's default configuration file is ignored, certificate verification remains enabled, and redirects are not followed. Each attempt is bounded by an eight-second timeout; failed attempts log a generic warning and do not change recovery decisions, the availability CSV or local monitoring results. No response body or credential is printed in the log. Local operation does not require the external service.

A valid heartbeat URL can be used to spoof monitoring signals, so treat it as a secret. If leaked, delete/recreate the affected UUID-based check and replace its URL locally. See [the Healthchecks ping API](https://healthchecks.io/docs/http_api/) and [privacy policy](https://healthchecks.io/privacy/).

For extended planned work during which the monitor itself will not execute, pause the external checks in the dashboard. To disable external reporting permanently, pause or delete the checks in the dashboard and remove the private configuration file (or empty both settings). The local monitor, recovery and existing statistics continue to work unchanged. The optional configuration file and secrets are never delivered as part of the repository.

This is not an end-to-end remote access test. Tailscale failures, login problems and audio streaming failures can occur even when both checks are up. The hosted monitoring and email delivery service can also fail independently.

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

A local HTTP check is not an end-to-end remote streaming check. Inspect Tailscale separately if local checks succeed but a remote client fails. The logs and CSV may also include deliberate recovery tests, which should be distinguished from unexpected production outages when interpreting reliability statistics.

The CSV uses the existing nine columns. The [reliability analytics application](../tools/music-server-stats/README.md) can ingest the unchanged file. Do not commit real CSVs, logs, local configuration, or device-specific identifiers. The CSV is not rotated by logrotate; archive it separately if long-term storage becomes a concern.

## Verification status and limitations

The scripts in this directory were validated on the Samsung Galaxy A12 running Android 13 on 16 December 2026, following migration from the earlier working deployment.

Verified operations:

- Normal startup and graceful shutdown.
- Shared configuration and process identification.
- Persistent maintenance mode and explicit resume.
- Scheduled automatic recovery after unexpected process termination.
- Recovery cooldown enforcement.
- Compatibility with historical availability measurements.
- Automatic server startup after reboot and first unlock.
- Persistence of scheduled monitoring across reboots.

The original 18 deployment regression tests passed. The optional external reporting integration adds 18 mocked-network tests, for 36 server tests in total. The new integration has passed offline tests; live-device and hosted email delivery validation are pending.

Validation was performed by migrating an existing working deployment. A completely fresh installation on another device has not yet been tested.

The watchdog cannot run if Android shuts down Termux and its scheduled jobs, and it cannot detect all remote-network/streaming failures. A wake lock does not guarantee process survival. Log rotation retains the original thresholds and copytruncate behavior; threshold-triggered rotation and interaction with live writers should be verified separately. Optional external heartbeat checks cover missed monitoring runs but do not verify remote streaming.
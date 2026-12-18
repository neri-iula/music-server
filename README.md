# Personal Music Server on Android

[![Python tests](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml/badge.svg?branch=main)](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml)

A personal music streaming server built using an old Samsung Galaxy A12, running Navidrome inside a Debian environment through Termux and PRoot-Distro.

The server streams a local music library to another Android phone over the home network or remotely through Tailscale. It uses an existing microSD music collection without reorganizing or copying the files.

The project also implements automated startup, periodic health monitoring, controlled automatic recovery, persistent availability measurements and a Python-based statistical analysis application with terminal reports, JSON export and graphical visualizations.

## Project overview

The goal of this project is to repurpose an old Android phone as a low-power personal music server, with automated operation and a way to measure its reliability. Power consumption has not been measured.

For the operational scripts, see the [server deployment guide](server/README.md). For the analysis application, see the [Music Server Statistics guide](tools/music-server-stats/README.md).

### Hardware and software

| Component | Details |
|---|---|
| Server device | Samsung Galaxy A12 Nacho (SM-A127F/DSN) |
| Operating system | Android 13 |
| Linux environment | Debian 13 (Trixie), ARM64 |
| Android terminal | Termux |
| Linux environment manager | PRoot-Distro 5.10.3 (tested) |
| Music server | Navidrome 0.64.2 |
| Audio processing | FFmpeg 7.1.5 |
| Music storage | 32 GB microSD card |
| Remote access | Tailscale |
| Client application | Subtracks (Android) |
| Server port | 4533 |
| Monitoring scheduler | Android JobScheduler via Termux:API |
| Statistical analysis | Python 3.14 (tested) |
| Data visualization | Matplotlib |
| Analysis workstation | Fedora Linux |
| Automated testing | Python unittest |

## Architecture

```mermaid
flowchart LR
    subgraph Phone["Samsung Galaxy A12 · Android 13"]
        SD["microSD card<br/>Music library"]
        subgraph Termux["Termux"]
            P["PRoot-Distro"]
            subgraph Debian["Debian 13 userspace"]
                N["Navidrome<br/>HTTP port 4533"]
            end
            P -->|Launches| N
        end
        SD -->|Bind mount| N
        T["Tailscale Android app"]
        T -->|HTTP| N
    end
    C["Android client<br/>Subtracks"]
    C -->|Encrypted tailnet connection| T
    C -->|Local network HTTP| N
```

The Android phone hosts the server. Termux provides a terminal environment, while PRoot-Distro runs Debian as a Linux userspace environment.

Debian is not a virtual machine: it shares the Android Linux kernel while providing its own userspace, package manager, libraries, and filesystem layout.

The microSD card is made accessible inside Debian through a PRoot bind mount.

## Installation and configuration

The following instructions describe the initial setup using the tested Debian 13 / ARM64 environment. Paths and device-specific values may need to be adapted. Commands marked **Termux** run in the Android terminal; commands marked **Debian** run inside the PRoot container. These instructions describe a new deployment; the refactored scripts were validated by migrating an existing server, not by reinstalling the complete system on a second device.

### 1. Install Termux

Install Termux from a trusted distribution source, such as F-Droid, and obtain its companion apps from compatible distribution sources. Open Termux, then grant storage access when prompted:

```bash
termux-setup-storage
```

Check that Termux can access the microSD card under `/storage/`. Android storage permissions apply even inside PRoot.

### 2. Install PRoot-Distro and Debian

Inside Termux:

```bash
pkg update && pkg upgrade
pkg install proot-distro
proot-distro install --name debian debian:13
```

The command uses a Debian 13 image tag and the container name `debian`, which is required by the deployment scripts. See the [PRoot-Distro documentation](https://github.com/termux/proot-distro) for the image-based installation syntax. Skip installation if you already have the intended container.

Log into Debian:

```bash
proot-distro login debian
```

Verify the architecture and distribution, then update the Debian packages:

```bash
uname -m
cat /etc/os-release
apt update && apt upgrade
```

The tested environment reports `aarch64` and Debian 13 (Trixie).

### 3. Install FFmpeg

Inside Debian:

```bash
apt install ffmpeg nano ca-certificates
```

### 4. Install Navidrome

Inside Debian, download the Linux ARM64 Debian package for the tested release, [Navidrome v0.64.2](https://github.com/navidrome/navidrome/releases/tag/v0.64.2), into a temporary working directory and name it `navidrome.deb`. Calculate its SHA-256 checksum:

```bash
sha256sum navidrome.deb
```

Compare it with the checksum published for the corresponding official release asset before proceeding. The tested installation extracted the executable rather than installing a system service:

```bash
dpkg-deb -x navidrome.deb extracted
install -m 755 extracted/usr/bin/navidrome /usr/local/bin/navidrome
navidrome --version
```

The deployment scripts expect the executable at `/usr/local/bin/navidrome`. Check for newer security updates before deploying a different version and validate it with the operational scripts.

### 5. Make the microSD music library accessible

Find the microSD card's actual Android storage path. It commonly resembles:

```text
/storage/YOUR-SDCARD-ID
```

The identifier is device-specific. Replace `YOUR-SDCARD-ID` with the actual directory name in every relevant command or configuration file.

While still inside Debian, create the bind destination and return to Termux:

```bash
mkdir -p /media/microsd
exit
```

In Termux, check that the music directory exists and log into Debian with the card bound into the Linux environment:

```bash
ls -ld /storage/YOUR-SDCARD-ID/Music
proot-distro login debian --bind /storage/YOUR-SDCARD-ID:/media/microsd
```

Inside this Debian session, verify the mounted library:

```bash
ls -ld /media/microsd/Music
```

The original music files remain on the microSD card. The bind option is required whenever a new PRoot session needs to access this path.

### 6. Configure Navidrome

Inside Debian, create the configuration directory and file:

```bash
mkdir -p /etc/navidrome
nano /etc/navidrome/navidrome.toml
```

Example configuration (also provided in [config/navidrome.example.toml](config/navidrome.example.toml)):

```toml
MusicFolder = "/media/microsd/Music"
DataFolder = "/var/lib/navidrome"

Address = "0.0.0.0"
Port = 4533

Scanner.Schedule = "@every 1h"
LogLevel = "info"
```

Create the data directory:

```bash
mkdir -p /var/lib/navidrome
```

Start Navidrome in the foreground for the initial test:

```bash
navidrome --configfile /etc/navidrome/navidrome.toml
```

Open the web interface on the server phone:

```text
http://127.0.0.1:4533
```

Create the administrator account through the web interface, then test playback. Keep this foreground instance running while configuring and testing remote playback in the next two steps.

### 7. Configure remote access with Tailscale

Install Tailscale on both Android phones and sign in to the same tailnet.

Enable Tailscale on the server phone and note its Tailscale IP address.

The client can connect to:

```text
http://SERVER-TAILSCALE-IP:4533
```

Replace `SERVER-TAILSCALE-IP` with the server phone's actual Tailscale IP address.

No router port forwarding is required.

The Tailscale tunnel encrypts traffic between devices. The HTTP connection is not independently encrypted outside that tunnel.

### 8. Install and configure Subtracks

Install Subtracks on the client Android phone.

Add the Navidrome server using the server's address and port:

```text
http://SERVER-TAILSCALE-IP:4533
```

Enter the Navidrome account credentials. Use a separate non-administrator account for everyday listening, if possible.

Subtracks communicates with Navidrome through the Subsonic API. Verify streaming from the client using the Tailscale address. Once this initial test succeeds, return to the Debian terminal, stop the foreground Navidrome instance with Ctrl+C, and run `exit` to return to Termux. Do not start a second instance while the initial one is still running.

## Automatic startup

The server is configured to start automatically after the Android phone boots.

Termux:Boot is used to execute a startup script.

Install the Termux:Boot Android application from the same distribution source as Termux and open it at least once. Allow the necessary background execution and disable battery restrictions for the server components where available.

Install the Termux-side utilities required by the operational scripts:

```bash
pkg install coreutils curl procps util-linux logrotate termux-api nano
```

Use the [server deployment guide](server/README.md) to install the startup, shutdown and monitoring scripts, shared helper, and local configuration. The installed startup script is located at `~/.termux/boot/start-music-server.sh`; it starts Debian with the microSD bind mount and launches Navidrome.

Keep backup copies and shared helper files outside the boot directory, so Termux:Boot does not run them as additional startup scripts.

The phone must be unlocked after a reboot before Android allows the relevant storage and application processes to operate normally.

Tailscale is configured to reconnect automatically using Android's Always-on VPN setting and unrestricted battery usage.

## Server deployment scripts

The repository includes version-controlled scripts, shared configuration, configuration templates, and automated tests for the Android server deployment.

The scripts are responsible for:

- Automatic startup through Termux:Boot.
- Graceful shutdown and persistent maintenance mode.
- Periodic health and storage monitoring.
- Controlled automatic recovery.
- Availability measurement collection.
- Log rotation.
- Optional external heartbeat and service-policy reporting.

Device-specific settings, including the microSD card path and Navidrome port, are maintained in `~/.config/music-server/server.conf` in Termux. The shared helper is installed at `~/.local/lib/music-server/common.sh`. The port must match the value in Debian's Navidrome configuration.

The [server deployment guide](server/README.md) provides installation, configuration, migration, testing, and operational instructions.

The original deployment scripts passed 18 offline regression tests and live-device migration validation on the Samsung Galaxy A12 running Android 13 on 16 December 2026.

Verified operations include normal startup, graceful shutdown, maintenance mode, scheduled automatic recovery, recovery cooldown enforcement, availability measurement recording, and automatic startup and monitoring after a reboot and first unlock. A complete fresh installation on another device has not yet been tested. Optional external monitoring has passed offline regression tests; validation on the physical server and of email delivery is pending.

## Monitoring

A monitoring script runs periodically through Android's JobScheduler using Termux:API.

### Required components

Both components are needed:

1. Install the Termux:API Android companion application from the same distribution source as Termux.
2. Install the command-line package:

```bash
pkg install termux-api
```

Test the integration:

```bash
termux-battery-status
```

### Monitoring script

The monitoring script is located at:

```text
~/bin/monitor-music-server.sh
```

It checks:

- Whether the microSD music directory is accessible.
- Whether Navidrome's process is running.
- Whether the local Navidrome HTTP endpoint responds successfully.
- Available storage in the relevant locations.
- Whether automatic recovery is required.

It records normal status, warnings and recovery events in:

```text
~/monitor.log
```

Storage warnings are configured at:

| Condition | Threshold |
|---|---:|
| Warning | 90% used |
| Critical | 95% used |

Concurrent monitoring executions are prevented using `flock`.

### Automatic recovery

The monitoring system supports controlled automatic recovery when Navidrome becomes unavailable.

The recovery mechanism includes:

- Repeated HTTP probes to confirm a failure.
- Validation of the recorded PRoot launcher and Navidrome process.
- Protection against duplicate server instances.
- A shared lifecycle lock to prevent overlapping startup and shutdown operations.
- A one-hour cooldown between automatic launch attempts; normal boot and explicit resume are not subject to that cooldown.
- A persistent maintenance flag that disables automatic recovery and ordinary boot-time startup.
- Verification that the HTTP endpoint becomes reachable following recovery.

Recovery is deliberately conservative. A second probe confirms a failed connection (HTTP `000` or no status) before requesting startup. HTTP error responses that still come from a listening service do not trigger automatic restart. The startup script refuses to launch a duplicate instance if it detects an existing Navidrome process or an occupied HTTP endpoint. It does not forcibly terminate a running but unresponsive launcher.

Automatic recovery has been manually verified by terminating Navidrome and allowing the scheduled monitoring job to restore service.

### Optional external monitoring

The monitor supports two optional [Healthchecks.io](https://healthchecks.io/) checks: a monitoring heartbeat and a Navidrome expected-health check evaluated after automatic recovery. The provider sends email alerts without requiring email-sending credentials on the Android server. Maintenance is treated as an expected operating state, not as evidence of playback availability.

Only signals and ordinary connection metadata leave the device; detailed diagnostics remain in local logs and the availability CSV. External checks are disabled unless configured and do not replace local recovery or logging. Missing heartbeats indicate lost reporting, not a proven power or connectivity failure. See the [external monitoring setup](server/README.md#optional-external-monitoring-and-email-alerts) for configuration, privacy considerations, validation and disabling instructions.

### Availability measurements

In addition to human-readable logs, the monitoring script records structured measurements in:

```text
~/.local/state/availability.csv
```

Each measurement contains timestamps, maintenance state, HTTP probe results and the outcome of an automatic recovery request, if applicable.

These measurements provide the input for the Python statistics application described below.

### JobScheduler configuration

After installing the monitoring script using the deployment guide, register the job in Termux:

```bash
termux-job-scheduler \
    --script "$HOME/bin/monitor-music-server.sh" \
    --job-id 4533 \
    --period-ms 900000 \
    --persisted true
```

Inspect the registration:

```bash
termux-job-scheduler --pending
```

To suspend only this monitoring job during planned deployment maintenance:

```bash
termux-job-scheduler --cancel --job-id 4533
```

Register it again using the command above when maintenance is complete.

The monitoring job uses Job ID `4533`, a requested period of `900000` milliseconds (15 minutes), and persisted scheduling.

The Android JobScheduler may defer execution due to Doze mode, battery conditions, or system scheduling decisions. The requested interval is not a guarantee of execution every 15 minutes.

The job was registered without an explicit network constraint. Its default network setting is `any`.

The battery-not-low constraint is enabled by default when it is not explicitly disabled.

## Reliability analysis and visualization

The repository includes a Python application for analyzing historical monitoring measurements.

See the [Music Server Statistics documentation](tools/music-server-stats/README.md) for installation instructions, command-line usage, statistical methodology and testing.

### Monitoring and analysis architecture

```mermaid
flowchart TD
    A["Navidrome HTTP endpoint"] --> B["Periodic monitoring"]
    B --> C["Automatic recovery"]
    C --> A
    B --> D["CSV measurements"]
    D --> E["Python statistical engine"]
    E --> F["Terminal and JSON reports"]
    E --> G["Matplotlib visualizations"]
```

### Capabilities

- HTTP health statistics.
- Automatic recovery statistics.
- Monitoring gap detection.
- Estimated availability and estimation coverage.
- Daily reliability analysis.
- Date-filtered reports.
- JSON serialization.
- SVG and PNG visualization export.

### Exporting monitoring data

The live availability CSV is stored in Termux's private application storage.

On the Android server, export a consistent snapshot while holding the monitoring lock:

```bash
flock -w 20 "$HOME/.local/state/music-server-monitor.lock" \
    cp "$HOME/.local/state/availability.csv" \
       "$HOME/storage/downloads/music-server-availability.csv"
```

Termux must have storage access configured. If the lock cannot be acquired within 20 seconds, retry after the current monitoring check finishes; do not assume the snapshot was updated.

From the repository root on the analysis workstation, with the Android phone connected through ADB:

```bash
adb pull /sdcard/Download/music-server-availability.csv \
    tools/music-server-stats/data/availability.real.csv
```

Real monitoring data is kept outside version control. Remove the exported shared-storage copy when it is no longer needed, and keep the original CSV in Termux's private storage.

### Running the application

```bash
cd tools/music-server-stats
python3 stats.py data/availability.real.csv
```

For graphical reports, install the optional visualization dependencies in a virtual environment. From `tools/music-server-stats/`, in Bash:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-viz.txt
```

If using Fish, activate the environment with `source .venv/bin/activate.fish` instead of `source .venv/bin/activate`. Generate the visualizations:

```bash
python visualize.py data/availability.real.csv
```

The application produces four charts:

| Chart | Description |
|---|---|
| Availability timeline | Estimated server state throughout the observed period |
| Time distribution | Healthy, unhealthy, maintenance and unknown time |
| Monitoring intervals | Actual execution intervals between monitoring checks |
| Daily availability | Daily estimated availability and estimation coverage |

### Testing

The statistical engine and visualization application are covered by 110 automated unit and integration tests. Run the following from `tools/music-server-stats/`, with Python 3.14 and the optional visualization dependencies installed for the complete suite:

```bash
python -m unittest discover -s tests -v
```

The statistical engine requires no third-party dependencies. Visualization tests are skipped when Matplotlib is not installed.

### Continuous integration

The project uses GitHub Actions to automatically verify both the reliability analytics application and the server deployment scripts on pushes and pull requests.

The CI workflow contains two independent testing jobs:

| Component | Automated tests |
|---|---:|
| Reliability analytics and visualization | 110 |
| Server deployment scripts | 36 |
| **Total** | **146** |

The server script tests use simulated system commands and service responses, allowing operational logic to be tested on Linux without requiring access to an Android device.

Automated tests complement, but do not replace, validation on the physical server.

To run the server script tests locally from the repository root:

```bash
python3 -m unittest discover -s server/tests -v
```

Workflow configuration: [`.github/workflows/python-tests.yml`](.github/workflows/python-tests.yml)

### Measurement limitations

Availability is estimated from periodic HTTP observations rather than continuous service measurements.

Intervals with insufficient or conflicting evidence are classified conservatively as unknown.

The application measures local Navidrome HTTP availability. It does not independently verify remote connectivity through Tailscale or successful music playback.

## Logging and log rotation

The project uses separate logs for different processes:

| Log file | Purpose |
|---|---|
| `~/navidrome.log` | Navidrome output |
| `~/navidrome-boot.log` | Startup script output |
| `~/monitor.log` | Monitoring results |

Log rotation is configured using `logrotate`.

Configuration file:

```text
~/.config/logrotate.conf
```

State file:

```text
~/.local/state/logrotate.status
```

Configured behavior:

- Navidrome log rotation threshold: 1 MiB.
- Monitoring and boot log rotation threshold: 256 KiB.
- Retain three archived logs.
- Compress rotated logs; compression of the newest rotated Navidrome log is delayed until the next rotation.
- Use `copytruncate` for the Navidrome log.

Log rotation runs at the end of monitoring checks, so the thresholds are not strict size caps. The configuration has been installed and dry-run validated. Actual threshold-triggered archive creation should be tested separately before considering log rotation fully verified.

## Stopping and resuming the server

A separate stop script is located at:

```text
~/bin/stop-music-server.sh
```

Stop the server:

```bash
~/bin/stop-music-server.sh
```

Stopping the server intentionally enables persistent maintenance mode. While maintenance mode is active, automatic recovery and ordinary boot-time startup are disabled.

Resume normal operation and start the server:

```bash
~/.termux/boot/start-music-server.sh --resume
```

Startup and shutdown operations are protected by a shared lifecycle lock.

## Security considerations

- Remote access is provided through Tailscale.
- No router port forwarding is configured.
- Tailscale encrypts traffic between devices in the tailnet.
- Navidrome listens on `0.0.0.0`, so it is reachable on all available IPv4 interfaces subject to network and OS restrictions; it is not restricted to the tailnet by this setting. Do not expose port 4533 publicly. Use only a trusted local network or the tailnet, and restrict tailnet access to intended devices.
- The server uses HTTP rather than independently configured HTTPS.
- HTTP traffic on the local network is not independently encrypted. Remote traffic carried through Tailscale is encrypted by the VPN tunnel.
- Server credentials and private configuration files should never be committed to the repository.
- Device-specific configuration is stored locally rather than committed to the repository.
- Runtime logs, availability measurements, PID files, and other operational state must remain outside version control.
- Local configuration files sourced by the shell scripts must contain only trusted Bash assignments.

## Troubleshooting

### Navidrome cannot find the music library

Check that the microSD card is mounted and that the bind mount points to the correct Android storage directory. After installing the managed scripts and local configuration, use the configured path in Termux:

```bash
(
    source "$HOME/.local/lib/music-server/common.sh" || exit 1
    ls -ld "$MUSIC_PATH"
    proot-distro login debian --bind="$BIND_SPEC" -- ls -ld /media/microsd/Music
)
```

A Debian session opened without the bind option will not necessarily see the microSD library.

### The server is not reachable

Check that Navidrome is running and listening on port `4533`.

Test locally in Termux using a GET request, matching the monitoring script:

```bash
curl --max-time 5 -s -o /dev/null \
    -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
tail -n 25 ~/navidrome-boot.log
tail -n 25 ~/navidrome.log
```

HTTP `302` is the normal redirect from the tested Navidrome root endpoint; HTTP `000` indicates that curl obtained no HTTP response. Other status codes require investigation. If the local check succeeds but remote playback fails, verify Tailscale connectivity and client configuration on both devices.

### The server does not start after reboot

Check that:

- Termux:Boot is installed.
- Termux:Boot has been opened at least once.
- The startup script is in `~/.termux/boot/`.
- The startup script has executable permissions.
- The Android phone has been unlocked after reboot.
- The persistent maintenance marker is absent unless the server was intentionally stopped. Check `~/.local/state/music-server.maintenance` and use the explicit resume command only if the server should be running.
- There are no backup scripts in the boot directory.

### Monitoring does not run at the expected interval

Android JobScheduler controls when the job executes. Doze mode and battery conditions can delay execution.

Check the job registration, Termux:API integration, and the most recent monitoring data:

```bash
termux-job-scheduler --pending
tail -n 20 ~/monitor.log
tail -n 3 ~/.local/state/availability.csv
```

See the [server deployment guide](server/README.md) for additional diagnostics and controlled migration instructions.

## Limitations

- The server depends on the Android phone remaining powered on.
- Android may restrict background execution.
- Performance and reliability depend on the phone's hardware and network connection.
- The microSD card must remain accessible.
- Automatic recovery depends on Android allowing the monitoring job to execute.
- Local HTTP health checks cannot detect every network or playback failure.
- Periodic monitoring cannot guarantee detection of short interruptions between observations.
- External reporting is optional, depends on the hosted provider and email delivery, and is not an end-to-end Tailscale or playback check.
- HTTPS is not independently configured on Navidrome.

## Possible future improvements

- Configure independent HTTPS access.
- Validate external monitoring and email notifications on the A12.
- Investigate end-to-end remote access checks and storage-specific alerts.
- Monitor CPU, memory, and device temperature.
- Measure streaming performance and network latency.
- Test log rotation under controlled conditions.
- Add example graphical reports to the documentation.
- Investigate automated transfer of monitoring measurements.
- Implement backup and disaster recovery procedures.

## Learning outcomes

This project provides practical experience with:

- Linux command-line administration.
- Debian package management.
- Android and Linux userspace environments.
- Process management and startup automation.
- Network services and HTTP.
- VPN-based remote access.
- Shell scripting and system monitoring.
- Log management and rotation.
- Configuration management and technical documentation.
- Python application development.
- CSV data validation and processing.
- Statistical analysis and reliability estimation.
- JSON serialization.
- Command-line interface design.
- Automated unit and integration testing.
- Mocking and regression testing.
- Data visualization with Matplotlib.
- Virtual environments and dependency management.
- Git-based version control and feature-branch development.

## Repository structure

```text
music-server/
├── README.md
├── .gitignore
├── .github/
│   └── workflows/
│       └── python-tests.yml
├── LICENSE
├── config/
│   └── navidrome.example.toml
├── server/
│   ├── .gitignore
│   ├── README.md
│   ├── config/
│   │   ├── healthchecks.conf.example
│   │   ├── logrotate.conf.example
│   │   └── music-server.example.conf
│   ├── lib/
│   │   └── common.sh
│   ├── scripts/
│   │   ├── monitor-music-server.sh
│   │   ├── start-music-server.sh
│   │   └── stop-music-server.sh
│   └── tests/
│       └── test_scripts.py
└── tools/
    └── music-server-stats/
        ├── README.md
        ├── .gitignore
        ├── stats.py
        ├── visualize.py
        ├── requirements-viz.txt
        ├── data/
        │   └── availability.sample.csv
        └── tests/
            ├── test_stats.py
            └── test_visualize.py
```

## References

- [Navidrome documentation](https://www.navidrome.org/docs/)
- [Navidrome GitHub repository](https://github.com/navidrome/navidrome)
- [Navidrome v0.64.2 release](https://github.com/navidrome/navidrome/releases/tag/v0.64.2)
- [Termux documentation](https://termux.dev/en/)
- [PRoot-Distro documentation](https://github.com/termux/proot-distro)
- [Tailscale documentation](https://tailscale.com/kb/)
- [Subtracks GitHub repository](https://github.com/austinried/subtracks)
- [Termux:Boot on F-Droid](https://f-droid.org/packages/com.termux.boot/)
- [Termux:API on F-Droid](https://f-droid.org/packages/com.termux.api/)
- [Subtracks on F-Droid](https://f-droid.org/packages/com.subtracks/)
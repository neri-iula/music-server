# Personal Music Server on Android

[![Python tests](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml/badge.svg?branch=main)](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml)

A personal music streaming server built using an old Samsung Galaxy A12, running Navidrome inside a Debian environment through Termux and PRoot-Distro.

The server streams a local music library to another Android phone over the home network or remotely through Tailscale. It uses an existing microSD music collection without reorganizing or copying the files.

The project also implements automated startup, periodic health monitoring,
controlled automatic recovery, persistent availability measurements and a
Python-based statistical analysis application with terminal reports, JSON
export and graphical visualizations.

## Project overview

The goal of this project is to repurpose an old Android phone into a low-power personal music server.

### Hardware and software

| Component | Details |
|---|---|
| Server device | Samsung Galaxy A12 Nacho (SM-A127F/DSN) |
| Operating system | Android 13 |
| Linux environment | Debian 13 (Trixie), ARM64 |
| Android terminal | Termux |
| Linux environment manager | PRoot-Distro |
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
flowchart TD
    A["microSD card<br/>Music library"] --> B["Android 13<br/>Samsung Galaxy A12"]
    B --> C["Termux"]
    C --> D["PRoot-Distro"]
    D --> E["Debian 13"]
    E --> F["Navidrome"]
    F --> G["HTTP port 4533"]
    G --> H["Tailscale VPN"]
    H --> I["Android client<br/>Subtracks"]
```

The Android phone hosts the server. Termux provides a terminal environment, while PRoot-Distro runs Debian as a Linux userspace environment.

Debian is not a virtual machine: it shares the Android Linux kernel while providing its own userspace, package manager, libraries, and filesystem layout.

The microSD card is made accessible inside Debian through a PRoot bind mount.

## Installation and configuration

The following instructions describe the main setup. Paths and device-specific values may need to be adapted.

### 1. Install Termux

Install Termux from a trusted distribution source, such as F-Droid.

Termux and its add-ons should come from compatible distribution sources.

### 2. Install PRoot-Distro and Debian

Inside Termux:

```bash
pkg update && pkg upgrade
pkg install proot-distro
proot-distro install debian
```

Log into Debian:

```bash
proot-distro login debian
```

Update Debian:

```bash
apt update && apt upgrade
```

### 3. Install FFmpeg

Inside Debian:

```bash
apt install ffmpeg
```

### 4. Install Navidrome

Download the ARM64 Linux release of Navidrome from its official release page.

Place the executable at:

```text
/usr/local/bin/navidrome
```

Make it executable:

```bash
chmod +x /usr/local/bin/navidrome
```

Check the installed version:

```bash
navidrome --version
```

### 5. Make the microSD music library accessible

Find the microSD card's actual Android storage path. It commonly resembles:

```text
/storage/YOUR-SDCARD-ID
```

The identifier is device-specific. Replace `YOUR-SDCARD-ID` with the actual directory name.

Log into Debian with the card bound into the Linux environment:

```bash
proot-distro login debian --bind /storage/YOUR-SDCARD-ID:/media/microsd
```

The music library should then be accessible inside Debian at:

```text
/media/microsd/Music
```

The original music files remain on the microSD card.

### 6. Configure Navidrome

Create the configuration directory and file:

```bash
mkdir -p /etc/navidrome
nano /etc/navidrome/navidrome.toml
```

Example configuration:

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

Start Navidrome:

```bash
navidrome --configfile /etc/navidrome/navidrome.toml
```

Open the web interface on the server phone:

```text
http://127.0.0.1:4533
```

Create the administrator account through the web interface.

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

Enter the Navidrome account credentials.

Subtracks communicates with Navidrome through the Subsonic API.

## Automatic startup

The server is configured to start automatically after the Android phone boots.

Termux:Boot is used to execute a startup script.

Install the Termux:Boot Android application from the same distribution source as Termux.

Create the boot script directory:

```bash
mkdir -p ~/.termux/boot
```

The startup script is located at:

```text
~/.termux/boot/start-music-server.sh
```

The script starts the Debian environment with the microSD bind mount and launches Navidrome.

The phone must be unlocked after a reboot before Android allows the relevant storage and application processes to operate normally.

Tailscale is configured to reconnect automatically using Android's Always-on VPN setting and unrestricted battery usage.

## Server deployment scripts

The repository includes version-controlled scripts, shared configuration,
configuration templates, and automated tests for the Android server deployment.

The scripts are responsible for:

- Automatic startup through Termux:Boot.
- Graceful shutdown and persistent maintenance mode.
- Periodic health and storage monitoring.
- Controlled automatic recovery.
- Availability measurement collection.
- Log rotation.

Device-specific settings, including the microSD card path and Navidrome
port, are maintained in a separate local configuration file.

The [server deployment guide](server/README.md) provides installation,
configuration, migration, testing, and operational instructions.

The refactored deployment scripts have passed offline regression testing.
Validation on the physical Android server is pending.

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

The monitoring system supports controlled automatic recovery when
Navidrome becomes unavailable.

The recovery mechanism includes:

- Repeated HTTP probes to confirm a failure.
- Validation of the recorded PRoot launcher and Navidrome process.
- Protection against duplicate server instances.
- A shared lifecycle lock to prevent overlapping startup and shutdown
  operations.
- A one-hour cooldown between automatic recovery attempts.
- A persistent maintenance flag that disables automatic recovery.
- Verification that the HTTP endpoint becomes reachable following
  recovery.

Recovery is deliberately conservative. The monitor does not forcibly
terminate unidentified processes or repeatedly restart an unresponsive
server without safeguards.

Automatic recovery has been manually verified by terminating Navidrome
and allowing the scheduled monitoring job to restore service.

### Availability measurements

In addition to human-readable logs, the monitoring script records
structured measurements in:

```text
~/.local/state/availability.csv
```

Each measurement contains timestamps, maintenance state, HTTP probe
results and the outcome of an automatic recovery request, if applicable.

These measurements provide the input for the Python statistics
application described below.

### JobScheduler configuration

```
termux-job-scheduler \
  --script "$HOME/bin/monitor-music-server.sh" \
  --job-id 4533 \
  --period-ms 900000 \
  --persisted true
```

The monitoring job uses Job ID `4533`, a requested period of `900000` milliseconds (15 minutes), and persisted scheduling.

The Android JobScheduler may defer execution due to Doze mode, battery conditions, or system scheduling decisions. The requested interval is not a guarantee of execution every 15 minutes.

The job was registered without an explicit network constraint. Its default network setting is `any`.

The battery-not-low constraint is enabled by default when it is not explicitly disabled.

## Reliability analysis and visualization

The repository includes a Python application for analyzing historical
monitoring measurements.

See the [Music Server Statistics documentation](tools/music-server-stats/README.md)
for installation instructions, command-line usage, statistical methodology
and testing.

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

The live availability CSV is stored in Termux's private application
storage.

On the Android server, export a consistent snapshot while holding the
monitoring lock:

```bash
flock -w 20 "$HOME/.local/state/music-server-monitor.lock" \
    cp "$HOME/.local/state/availability.csv" \
       "$HOME/storage/downloads/music-server-availability.csv"
```

Termux must have storage access configured.

From the repository root on the analysis workstation, with the Android
phone connected through ADB:

```bash
adb pull /sdcard/Download/music-server-availability.csv \
    tools/music-server-stats/data/availability.real.csv
```

Real monitoring data is kept outside version control.

### Running the application

```bash
cd tools/music-server-stats
python3 stats.py data/availability.real.csv
```

For graphical reports, install the optional visualization dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-viz.txt
```

Generate the visualizations:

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

The statistical engine and visualization application are covered by
110 automated unit and integration tests.

```bash
python -m unittest discover -s tests -v
```

The statistical engine requires no third-party dependencies.
Visualization tests are skipped when Matplotlib is not installed.

### Continuous integration

The project uses GitHub Actions to automatically verify both the reliability
analytics application and the server deployment scripts on pushes and pull
requests.

The CI workflow contains two independent testing jobs:

| Component | Automated tests |
|---|---:|
| Reliability analytics and visualization | 110 |
| Server deployment scripts | 18 |
| **Total** | **128** |

The server script tests use simulated system commands and service responses,
allowing operational logic to be tested on Linux without requiring access
to an Android device.

Automated tests complement, but do not replace, validation on the physical
server.

To run the server script tests locally from the repository root:

```bash
python3 -m unittest discover -s server/tests -v
```

Workflow configuration:
[`.github/workflows/python-tests.yml`](.github/workflows/python-tests.yml)

### Measurement limitations

Availability is estimated from periodic HTTP observations rather than
continuous service measurements.

Intervals with insufficient or conflicting evidence are classified
conservatively as unknown.

The application measures local Navidrome HTTP availability.
It does not independently verify remote connectivity through Tailscale
or successful music playback.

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

- Navidrome log rotation threshold: 1 MB.
- Monitoring and boot log rotation threshold: 256 KB.
- Retain three archived logs.
- Compress rotated logs.
- Use `copytruncate` for the Navidrome log.

The configuration has been installed and dry-run validated. Actual threshold-triggered archive creation should be tested separately before considering log rotation fully verified.

## Stopping and resuming the server

A separate stop script is located at:

```text
~/bin/stop-music-server.sh
```

Stop the server:

```bash
~/bin/stop-music-server.sh
```

Stopping the server intentionally enables persistent maintenance mode.
While maintenance mode is active, automatic recovery is disabled.

Resume normal operation and start the server:

```bash
~/.termux/boot/start-music-server.sh --resume
```

Startup and shutdown operations are protected by a shared lifecycle lock.

## Security considerations

- Remote access is provided through Tailscale.
- No router port forwarding is configured.
- Tailscale encrypts traffic between devices in the tailnet.
- Navidrome listens on `0.0.0.0`, meaning it binds to all available network interfaces.
- The server uses HTTP rather than independently configured HTTPS.
- HTTP traffic on the local network is not independently encrypted. Remote traffic carried through Tailscale is encrypted by the VPN tunnel.
- Server credentials and private configuration files should never be committed to the repository.
- Device-specific configuration is stored locally rather than committed
  to the repository.
- Runtime logs, availability measurements, PID files, and other operational
  state must remain outside version control.
- Local configuration files sourced by the shell scripts must contain
  only trusted Bash assignments.

## Troubleshooting

### Navidrome cannot find the music library

Check that the microSD card is mounted and that the bind mount points to the correct Android storage directory.

Inside Debian:

```bash
ls /media/microsd/Music
```

### The server is not reachable

Check that Navidrome is running and listening on port `4533`.

Test locally:

```bash
curl -I http://127.0.0.1:4533
```

For remote access, verify that Tailscale is connected on both devices.

### The server does not start after reboot

Check that:

- Termux:Boot is installed.
- Termux:Boot has been opened at least once.
- The startup script is in `~/.termux/boot/`.
- The startup script has executable permissions.
- The Android phone has been unlocked after reboot.

### Monitoring does not run at the expected interval

Android JobScheduler controls when the job executes. Doze mode and battery conditions can delay execution.

Check the job registration and Termux:API installation.

## Limitations

- The server depends on the Android phone remaining powered on.
- Android may restrict background execution.
- Performance and reliability depend on the phone's hardware and network connection.
- The microSD card must remain accessible.
- Automatic recovery depends on Android allowing the monitoring job
  to execute.
- Local HTTP health checks cannot detect every network or playback
  failure.
- Periodic monitoring cannot guarantee detection of short interruptions
  between observations.
- No remote alerting system is configured.
- HTTPS is not independently configured on Navidrome.

## Possible future improvements

- Configure independent HTTPS access.
- Add external monitoring and remote notifications.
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
- [Termux documentation](https://termux.dev/en/)
- [PRoot-Distro documentation](https://github.com/termux/proot-distro)
- [Tailscale documentation](https://tailscale.com/kb/)
- [Subtracks GitHub repository](https://github.com/austinried/subtracks)
- [Termux:Boot on F-Droid](https://f-droid.org/packages/com.termux.boot/)
- [Subtracks on F-Droid](https://f-droid.org/packages/com.subtracks/)

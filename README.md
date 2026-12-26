# Personal Music Server on Android

[![Python tests](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml/badge.svg?branch=main)](https://github.com/neri-iula/music-server/actions/workflows/python-tests.yml)

A self-hosted music server built from a repurposed Android phone, running
Navidrome in a Debian userspace through Termux and PRoot-Distro. It streams an
existing microSD music library over the home network or remotely through
Tailscale.

This is a personal infrastructure project with reproducible deployment and
operation, rather than a general-purpose Android server distribution. The
repository documents a working reference environment and provides configurable
scripts, reliability analysis and automated tests. Other devices may require
adaptation.

## Capabilities

- Stream music through Navidrome's web interface or a Subsonic-compatible client
  such as Subtracks.
- Start automatically after boot and first unlock; stop gracefully for planned
  maintenance.
- Check local HTTP health, process identity, storage accessibility and free
  space; attempt controlled recovery from connection failures.
- Record logs and structured availability measurements, with size-based log
  rotation.
- Optionally send monitoring heartbeat and service-health signals to
  [Healthchecks.io](https://healthchecks.io/) for email alerts.
- Analyze historical measurements offline using Python, with terminal and JSON
  reports and four graphical visualizations.
- Optionally synchronize metrics to a separate private GitHub repository and
  generate daily reports using GitHub Actions.
- Follow a manual encrypted backup and recovery procedure for application data
  and local configuration.

## Reference environment

| Component | Tested configuration |
|---|---|
| Server | Samsung Galaxy A12 Nacho (SM-A127F/DSN), Android 13 |
| Linux userspace | [Debian](https://www.debian.org/) 13 (Trixie), ARM64, through [Termux](https://termux.dev/en/) / [PRoot-Distro](https://github.com/termux/proot-distro) 5.12.0 |
| Music server | [Navidrome](https://www.navidrome.org/) 0.64.2, [FFmpeg](https://ffmpeg.org/) 7.1.5 |
| Storage | 32 GB microSD card; existing music directory |
| Access | HTTP port 4533, [Tailscale](https://tailscale.com/kb/), [Subtracks](https://github.com/austinried/subtracks) on Android |
| Scheduling | [Termux:Boot](https://f-droid.org/packages/com.termux.boot/) and Android JobScheduler through [Termux:API](https://f-droid.org/packages/com.termux.api/) |
| Analysis workstation | [Fedora Linux](https://fedoraproject.org/), [Python](https://www.python.org/) 3.14, optional [Matplotlib](https://matplotlib.org/) |

These are reference versions, not a compatibility guarantee for other hardware
or releases. No power-consumption benchmark has been performed.

## Architecture

```mermaid
flowchart LR
    subgraph Phone["Android server"]
        SD["microSD music library"]
        subgraph Termux["Termux"]
            B["Termux:Boot"]
            J["Scheduled monitor"]
            P["PRoot / Debian / Navidrome"]
            CSV["Logs and availability CSV"]
            B -->|Startup| P
            J -->|Local HTTP check / recovery| P
            J --> CSV
            SD -->|Bind mount| P
        end
        T["Tailscale"]
        T -->|HTTP| P
    end
    C["Music client"] -->|Tailnet| T
    C -->|Local HTTP| P
    J -.->|Optional heartbeat / policy| H["Healthchecks.io"]
    H -.->|Email| U["Owner"]
    CSV -->|Manual export| A["Offline Python analytics"]
    CSV -.->|Optional daily sync| M["Private metrics repository"]
    M --> G["GitHub Actions reports"]
```

PRoot-Distro supplies a Debian userspace sharing the Android kernel; it is not a
virtual machine. The existing music files are accessed through a bind mount,
while application data and operational state remain on the device. Monitoring
and recovery run locally even when external reporting is disabled.

## Setup and operation

Follow these guides in order for a new deployment, or use the operational guide
to update an existing server.

| Guide | Purpose |
|---|---|
| [Initial setup](docs/setup.md) | Install Termux, Debian, FFmpeg, Navidrome and Tailscale; verify playback |
| [Server operations](server/README.md) | Deploy and configure scripts, schedule checks, enable optional alerts, operate and troubleshoot the server |
| [Optional metrics synchronization](server/metrics-sync.md) | Back up the CSV to a separate private repository and generate daily reports |
| [Reliability analytics](tools/music-server-stats/README.md) | Export and analyze monitoring measurements, generate reports and understand the estimation methodology |
| [Manual backup and restoration](server/backup-restore.md) | Preserve application data and configuration off-device and recover a deployment |

On an already configured server, the usual controls in Termux are:

| Operation | Command |
|---|---|
| Stop and enable persistent maintenance | `~/bin/stop-music-server.sh` |
| Resume normal operation | `~/.termux/boot/start-music-server.sh --resume` |

Use the appropriate command only when you intend to change the server's state.

## Reliability and limitations

Startup, graceful shutdown, maintenance, scheduled recovery, cooldown,
measurement collection, reboot and first-unlock behavior have been verified on
the reference phone. Optional external reporting has also been exercised on that
phone, with email notification behavior tested using a separate check.

- The deployment instructions are based on migration and operation of an
  existing working system. A completely fresh end-to-end installation on another
  device has not been validated.
- Android can defer scheduled checks or terminate background processes. A wake
  lock does not guarantee survival; the watchdog needs Termux and its scheduled
  job to run.
- The nominal monitoring period is 15 minutes. HTTP observations provide an
  estimate of local service availability, not continuous uptime or successful
  playback.
- External heartbeat reports can detect a loss of reporting, but cannot
  distinguish power loss, connectivity failure, job cancellation or other
  causes. They do not independently test Tailscale or audio playback.
- Manual and autonomously scheduled private metrics synchronization and the
  hosted reporting workflow have been verified on the reference deployment. The
  daily job is not guaranteed to run at a fixed time; reports describe a rolling
  24-hour window, while the cumulative CSV preserves previously recorded
  observations.
- Size-based log rotation, compression, retention and continued writes through
  an open file descriptor have been verified with isolated synthetic logs on the
  phone. This does not guarantee lossless rotation of active production logs.
- The manual backup and restoration guide has been prepared and its archive and
  CSV recovery logic checked offline. An encrypted off-device backup and a
  complete restoration on Android have not yet been exercised.

## Security and private data

The reference deployment uses Tailscale for remote access without public port
forwarding. Navidrome listens on all IPv4 interfaces and serves HTTP; the
Tailscale tunnel protects remote traffic, but direct LAN HTTP is not
independently encrypted. Use a trusted network, restrict access to intended
tailnet devices, and do not expose the HTTP port publicly.

Keep actual credentials, per-check ping URLs, device-specific configuration,
logs, databases and real availability measurements out of this public source
repository. Optional real CSV synchronization uses a separate private
repository; its dedicated SSH key stays in Termux private storage. The
repository uses example configuration and synthetic test data instead of live
credentials and measurements. See the
[external monitoring configuration](server/README.md#optional-external-monitoring-and-email-alerts)
for its privacy and operational implications.

## Testing

[GitHub Actions](.github/workflows/python-tests.yml) runs regression tests for
both components. The server tests simulate Android and service commands on
Linux; the analytics tests cover CSV validation, statistical calculations, CLI
reports and graphical exports. Automated tests complement rather than replace
device validation.

From the repository root, using the reference Python version:

```bash
python3 -m unittest discover -s server/tests -v

cd tools/music-server-stats
python3 -m unittest discover -s tests -p test_stats.py -v
```

Install the optional visualization dependencies as described in the
[analytics guide](tools/music-server-stats/README.md#installation) before
running its complete test suite.

## Learning objectives

Beyond providing a functional personal music server, this project serves as a
practical exploration of:

- Linux system administration and networking.
- Service lifecycle management and shell automation.
- Reliability monitoring and controlled recovery.
- Python-based data processing and statistical analysis.
- Automated testing, continuous integration and reproducible deployment.

## Maintenance priorities

The project is intended for ongoing personal use rather than continuous feature
expansion. Recommended maintenance consists of:

- Keep a separate copy of the music library, and create an encrypted off-device
  backup after deployment and significant updates.
- Check that monitoring and optional metrics synchronization remain operational
  after upgrades or configuration changes.
- Inspect failures when they occur; revalidate affected operations rather than
  assuming previous tests cover every change.

Additional telemetry, independent HTTPS, remote playback checks or further tools
are optional and should be considered only when an operational need or a
specific learning objective justifies them. Broad device support and production
availability guarantees are outside this project's scope.

## Repository layout

```text
music-server/
├── README.md
├── LICENSE
├── config/                     # Example Navidrome configuration
├── docs/
│   └── setup.md
├── server/                     # Termux operational scripts, templates and tests
├── tools/
│   └── music-server-stats/     # Offline Python analysis and visualization
└── .github/workflows/          # Continuous integration
```

## License

The project's scripts, analysis tools and documentation are provided under the
[MIT license](LICENSE). Third-party applications and dependencies retain their
respective licenses.

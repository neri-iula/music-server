# Music Server Statistics

A Python command-line application for analyzing monitoring data collected from a
self-hosted Android-based music server running Navidrome.

The application processes CSV measurements produced by the server's monitoring
system and generates reliability statistics, structured reports and graphical
visualizations. It is an offline analysis tool, not an independent external
monitor.

See the [project overview](../../README.md) for the architecture and scope, and
the [server operations guide](../../server/README.md) for monitoring and
[exporting measurements](../../server/README.md#exporting-monitoring-data).

## Features

- CSV loading and input validation
- HTTP endpoint health analysis
- Automatic recovery statistics
- Monitoring gap detection
- Conservative availability estimation
- Estimation coverage calculation
- UTC daily statistics aggregation
- Date filtering
- Human-readable terminal reports
- JSON export
- SVG and PNG visualization export
- Automated unit and integration tests

## Architecture

```mermaid
flowchart TD
    A["Monitoring CSV"] --> B["Data validation"]
    B --> C["Date filtering"]
    C --> D["Statistical engine"]
    D --> E["Terminal report"]
    D --> F["JSON report"]
    D --> G["Graphical visualizations"]
```

## Project structure

```text
music-server-stats/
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

## Installation

The statistical engine uses only the Python standard library. The reference
Python version is 3.14. Run commands in this guide from the
`tools/music-server-stats/` directory.

Graphical visualization requires Matplotlib.

No third-party packages are needed for terminal or JSON reports. To enable
graphical visualizations, create a virtual environment (Bash example):

```bash
python3 -m venv .venv
source .venv/bin/activate
```

For Fish, activate with `source .venv/bin/activate.fish` instead. Install the
optional visualization dependencies:

```bash
python -m pip install -r requirements-viz.txt
```

## Usage

### Terminal report

Analyze the bundled sample dataset:

```bash
python3 stats.py
```

Analyze a custom dataset (first export and copy your actual monitoring CSV as
described in the
[server guide](../../server/README.md#exporting-monitoring-data)):

```bash
python3 stats.py data/availability.real.csv
```

Restrict the analysis to measurements whose check-start timestamps fall within
the last seven days relative to the current time:

```bash
python3 stats.py data/availability.real.csv --last-days 7
```

Specify a custom monitoring gap threshold:

```bash
python3 stats.py data/availability.real.csv --gap-minutes 30
```

### JSON export

```bash
python3 stats.py data/availability.real.csv --format json
```

Export the report to a file:

```bash
mkdir -p reports

python3 stats.py data/availability.real.csv \
    --format json > reports/report.json
```

### Graphical visualizations

With the virtual environment activated:

```bash
python visualize.py
```

Generate visualizations from a custom dataset:

```bash
python visualize.py data/availability.real.csv
```

Generate PNG reports:

```bash
python visualize.py data/availability.real.csv \
    --format png \
    --output-dir reports/png
```

Generate a report for the last seven days:

```bash
python visualize.py data/availability.real.csv \
    --last-days 7 \
    --output-dir reports/weekly
```

### Command-line help

```bash
python3 stats.py --help
python visualize.py --help
```

## Visualizations

The application generates four graphical reports:

| Visualization | Purpose |
|---|---|
| Availability timeline | Shows the estimated server state over time |
| Time distribution | Shows the proportion of time assigned to each state |
| Monitoring intervals | Shows elapsed time between monitoring checks |
| Daily availability | Shows daily availability and estimation coverage |

Generated reports are saved as SVG by default in the `reports/` directory. PNG
is also supported through `--format png`; use `--output-dir` to change the
destination.

## Data format

The application expects a CSV file containing the following fields:

| Field | Description |
|---|---|
| `check_started` | Monitoring check start timestamp |
| `first_probe` | Initial HTTP probe timestamp |
| `last_probe` | Final HTTP probe timestamp |
| `check_finished` | Monitoring check completion timestamp |
| `maintenance_start` | Maintenance state at check start (0 = off, 1 = on) |
| `maintenance_end` | Maintenance state at check end (0 = off, 1 = on) |
| `http_initial` | HTTP status before any recovery attempt |
| `http_final` | Final observed HTTP status |
| `startup_exit_code` | Startup command exit code, or `none` if no recovery was requested |

Timestamps are represented as Unix seconds. A normal HTTP status is recorded as
a three-digit value; `000` indicates that no HTTP response was received. The
monitor records `unknown` when a status is unavailable. The bundled CSV is
synthetic example data, not a record of the live server.

## Statistical methodology

### Check-based success rates

The initial and final success rates are calculated independently as the number
of healthy checks divided by the number of classified healthy and unhealthy
checks, expressed as a percentage. Checks in maintenance mode, maintenance
transitions and unknown HTTP statuses are excluded from these rates.

HTTP responses from 200 to 399 are classified as healthy. The no-response status
`000`, as well as HTTP codes from 100 to 199 or 400 to 599, are classified as
unhealthy. Other values are classified as unknown. This is the project's HTTP
health convention, not a guarantee of playable audio.

The recovery summary counts requests to the startup script, completed startups
(exit code 0), deferred attempts (75), failed attempts, and observed
restorations. Observed recovery time is measured from the first to the final
probe when a recovery request and an unhealthy-to-healthy transition are
recorded. It is not necessarily the total outage duration.

### Estimated availability

Estimated availability is calculated as:

$$
A = \frac{T_{\text{healthy}}}{T_{\text{healthy}} + T_{\text{unhealthy}}} \times 100
$$

Unknown time and maintenance time are excluded from this metric. When no healthy
or unhealthy duration is available, the estimated availability is undefined and
displayed as `N/A` (or `null` in JSON).

### Estimation coverage

Estimation coverage is calculated as:

$$
C = \frac{T_{\text{total}} - T_{\text{unknown}}}{T_{\text{total}}} \times 100
$$

This indicates how much of the observed period could be assigned an estimated
state, including maintenance. It is undefined when the observed period has zero
duration. High estimated availability should always be interpreted alongside
coverage: a 100% estimate with low coverage is not evidence that the server was
continuously available.

### Time estimation

Intervals between consecutive observations are classified as:

- Healthy
- Unhealthy
- Maintenance
- Unknown

Intervals whose endpoint states differ, or whose duration exceeds the configured
monitoring gap threshold, are classified as unknown. Intervals between matching
known states that do not exceed the threshold are assigned that state. A
maintenance transition within a check is treated conservatively as unknown.
Zero-length intervals contribute no duration.

The default gap threshold is 45 minutes.

Daily statistics are grouped by UTC calendar days. Intervals crossing midnight
are split between the corresponding days. Daily percentages describe each day's
observed period, which may be shorter than 24 hours.

## Limitations

- Availability is estimated from periodic observations rather than continuous
  monitoring.
- Short interruptions between observations may remain undetected.
- The monitored HTTP endpoint is local to the server. Successful checks do not
  necessarily demonstrate external availability through Tailscale.
- Monitoring execution intervals may vary due to Android scheduling.
- Estimation coverage refers to the observed period, not necessarily the entire
  requested date range. No availability is extrapolated before the first or
  after the last observation.
- Missing percentages are represented as `N/A` in terminal reports and `null` in
  JSON reports. An empty dataset does not establish either availability or
  downtime.
- Deliberate failure/recovery tests performed with maintenance mode off can be
  recorded as unhealthy checks and affect results.

## Testing

From this directory, run the complete test suite with the optional visualization
dependencies installed:

```bash
python -m unittest discover -s tests -v
```

The tests cover statistical calculations, CSV validation, edge cases, report
generation, visualization data and command-line integration. The
[CI workflow](../../.github/workflows/python-tests.yml) runs the
standard-library tests separately before installing the visualization
dependencies and running the full suite.

Visualization tests are skipped when Matplotlib is not installed.

## Privacy

Keep real monitoring datasets and generated reports private. Real datasets in
`data/`, virtual environments, generated files in `reports/`, and Python
bytecode are ignored by Git; custom paths may need additional ignore rules.
Review files before staging them.

The bundled sample dataset is provided for demonstration and reproducible
testing.

## License

This application is part of the parent Music Server project and is distributed
under the same [MIT license](../../LICENSE).

# Music Server Statistics

A Python command-line application for analyzing monitoring data
collected from a self-hosted Android-based music server running
Navidrome.

The application processes CSV measurements produced by the server's
monitoring system and generates reliability statistics, structured
reports and graphical visualizations.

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

The statistical engine uses only the Python standard library.
The application has been developed and tested using Python 3.14.

Graphical visualization requires Matplotlib.

From this directory, create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the optional visualization dependencies:

```bash
python -m pip install -r requirements-viz.txt
```

## Usage

### Terminal report

Analyze the bundled sample dataset:

```bash
python3 stats.py
```

Analyze a custom dataset:

```bash
python3 stats.py data/availability.real.csv
```

Restrict the analysis to measurements from the last seven days:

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

Generate a weekly report:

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

Generated reports are stored in the `reports/` directory by default.

## Data format

The application expects a CSV file containing the following fields:

| Field | Description |
|---|---|
| `check_started` | Monitoring check start timestamp |
| `first_probe` | Initial HTTP probe timestamp |
| `last_probe` | Final HTTP probe timestamp |
| `check_finished` | Monitoring check completion timestamp |
| `maintenance_start` | Maintenance state at check start |
| `maintenance_end` | Maintenance state at check end |
| `http_initial` | HTTP status before any recovery attempt |
| `http_final` | Final observed HTTP status |
| `startup_exit_code` | Result of an automatic recovery request |

Timestamps are represented as Unix seconds.

## Statistical methodology

### Estimated availability

Estimated availability is calculated as:

$$
A = \frac{T_{\text{healthy}}}
{T_{\text{healthy}} + T_{\text{unhealthy}}} \times 100
$$

Unknown time and maintenance time are excluded from this metric.

### Estimation coverage

Estimation coverage is calculated as:

$$
C = \frac{T_{\text{total}} - T_{\text{unknown}}}
{T_{\text{total}}} \times 100
$$

This indicates how much of the observed period could be assigned
an estimated state.

### Time estimation

Intervals between consecutive observations are classified as:

- Healthy
- Unhealthy
- Maintenance
- Unknown

Intervals whose endpoint states differ, or whose duration exceeds
the configured monitoring gap threshold, are classified as unknown.

The default gap threshold is 45 minutes.

Daily statistics are grouped by UTC calendar days. Intervals crossing
midnight are split between the corresponding days.

## Limitations

- Availability is estimated from periodic observations rather than
  continuous monitoring.
- Short interruptions between observations may remain undetected.
- The monitored HTTP endpoint is local to the server. Successful
  checks do not necessarily demonstrate external availability through
  Tailscale.
- Monitoring execution intervals may vary due to Android scheduling.
- Estimation coverage refers to the observed period, not necessarily
  the entire requested date range.
- Missing percentages are represented as `N/A` in terminal reports
  and `null` in JSON reports.

## Testing

Run the complete test suite:

```bash
python -m unittest discover -s tests -v
```

The test suite currently contains 110 tests covering statistical
calculations, CSV validation, edge cases, report generation,
visualization data and command-line integration.

Visualization tests are skipped when Matplotlib is not installed.

## Privacy

Real monitoring datasets, virtual environments, generated reports
and Python bytecode are excluded from version control.

The bundled sample dataset is provided for demonstration and
reproducible testing.

## License

This application is part of the parent Music Server project and
is distributed under the same MIT license.

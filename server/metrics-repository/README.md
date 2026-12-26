# Private music-server metrics

Off-device copy of the availability measurements from the Android music server,
with automated reliability reports. This repository is private and contains
operational data rather than application source.

## Latest report

After the first successful upload and reporting workflow:

- [Text report](reports/latest/report.txt)
- [Structured report (JSON)](reports/latest/report.json)
- [Generation metadata](reports/latest/metadata.json)
- [Cumulative measurements (CSV)](availability.csv)

### Visualizations

![Availability timeline](reports/latest/timeline.svg)

![Time distribution](reports/latest/time_distribution.svg)

![Monitoring intervals](reports/latest/monitoring_intervals.svg)

![Daily reliability](reports/latest/daily_availability.svg)

Each sync requests a report for the rolling 24 hours preceding generation.
Timestamps and dates in the cloud reports use UTC. See the metadata for the
actual window and latest observation. The source CSV includes the entire
accumulated monitoring history, whereas the charts and reports use only the
recent window. Availability and coverage are estimates based on observed
intervals, not a continuous remote playback test.

Previous published measurements and reports are retained in Git history. No new
report is generated when the phone cannot upload or its CSV is unchanged. Check
timestamps to distinguish current and stale reports.

## Operation

The A12 commits CSV snapshots; GitHub Actions generates the report using a
pinned revision of the public
[music-server](https://github.com/neri-iula/music-server) analytics tool.
Neither Python visualization dependencies nor a separate report-generation job
are required on the phone.

Keep this repository private. Do not commit credentials, private SSH keys,
server configuration, application databases, logs or music files. Do not edit
the synchronized CSV manually. See the source project's
[deployment instructions](https://github.com/neri-iula/music-server/blob/main/server/metrics-sync.md)
for configuration and troubleshooting.

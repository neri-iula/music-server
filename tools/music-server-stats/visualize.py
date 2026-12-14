import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import argparse
import csv
from matplotlib.patches import Patch
from pathlib import Path
from datetime import datetime, timezone
from datetime import timedelta

from stats import (
    load_checks, 
    build_observations, 
    build_timeline, 
    format_duration, 
    estimate_time, 
    build_monitoring_intervals,
    summarize_timeline_by_day,
    summarize_time_metrics,
    positive_int, 
    filter_recent_checks
)


STATE_COLORS = {
    "healthy": "#22a06b",
    "unhealthy": "#dc4545",
    "maintenance": "#e5ab40",
    "unknown": "#9ca3af"
}


def plot_timeline(timeline: list[dict], output_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(12, 3))

    ax.set_title("Music Server Availability Timeline")

    if not timeline:
        ax.text(
            0.5, 0.5,
            "Insufficient monitoring data",
            transform=ax.transAxes,
            ha="center",
            va="center"
        )
        ax.set_axis_off()

    else:
        for interval in timeline:
            start = datetime.fromtimestamp(
                interval["start"], tz=timezone.utc
            )

            position = mdates.date2num(start)
            width = interval["duration_seconds"] / 86400
            color = STATE_COLORS[interval["state"]]

            ax.broken_barh(
                [(position, width)],
                (0.25, 0.5),
                facecolors=color
            )

        locator = mdates.AutoDateLocator(tz=timezone.utc)

        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(
            mdates.ConciseDateFormatter(locator, tz=timezone.utc)
        )

        ax.set_xlabel("Time (UTC)")
        ax.set_yticks([])
        ax.set_ylim(0, 1)
        ax.margins(x=0)

        legend_handles = [
            Patch(facecolor=color, label=state.capitalize())
            for state, color in STATE_COLORS.items()
        ]

        ax.legend(
            handles=legend_handles,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.25),
            ncol=4
        )

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def plot_time_distribution(
    time_summary: dict,
    output_path: Path
) -> None:
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.set_title("Music Server Time Distribution")

    total = time_summary["total_seconds"]

    if total == 0:
        ax.text(
            0.5, 0.5,
            "Insufficient monitoring data",
            transform=ax.transAxes,
            ha="center",
            va="center"
        )
        ax.set_axis_off()

    else:
        labels = []
        percentages = []
        colors = []
        durations = []

        for state, color in STATE_COLORS.items():
            seconds = time_summary[f"{state}_seconds"]

            labels.append(state.capitalize())
            percentages.append(seconds / total * 100)
            colors.append(color)
            durations.append(format_duration(seconds))

        bars = ax.barh(
            labels,
            percentages,
            color=colors
        )

        ax.set_xlabel("Percentage of observed time")
        ax.set_xlim(0, 120)
        ax.set_xticks(range(0, 101, 20))
        ax.invert_yaxis()

        bar_labels = [
            f"{percentage:.2f}% ({duration})"
            for percentage, duration in zip(
                percentages, durations
            )
        ]

        ax.bar_label(
            bars,
            labels=bar_labels,
            padding=5
        )

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def plot_monitoring_intervals(
    intervals: list[dict],
    output_path: Path,
    threshold_seconds: int = 2700
) -> None:
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.set_title("Music Server Monitoring Intervals")

    if not intervals:
        ax.text(
            0.5, 0.5,
            "Insufficient monitoring data",
            transform=ax.transAxes,
            ha="center",
            va="center"
        )
        ax.set_axis_off()

    else:
        timestamps = [mdates.date2num(datetime.fromtimestamp(interval["end"], tz=timezone.utc)) for interval in intervals]
        minutes = [(interval["duration_seconds"]/60) for interval in intervals]
        colors = ["red" if (interval["duration_seconds"] > threshold_seconds) else "blue" for interval in intervals ]

        ax.scatter(
            timestamps,
            minutes,
            c=colors,
            s=20
        )

        ax.axhline(
            y=15,
            color="#22a06b",
            linestyle="--",
            label="Nominal interval (15 min)"
        )

        ax.axhline(
            y=threshold_seconds / 60,
            color="#dc4545",
            linestyle="--",
            label=f"Gap threshold ({threshold_seconds / 60:g} min)"
        )

        locator = mdates.AutoDateLocator(tz=timezone.utc)

        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(
            mdates.ConciseDateFormatter(
                locator,
                tz=timezone.utc
            )
        )

        ax.set_xlabel("Time (UTC)")
        ax.set_ylabel("Monitoring interval (minutes)")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.2)
        ax.legend()

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)
    

def plot_daily_availability(
    daily_summary: dict,
    output_path: Path
) -> None:
    fig, ax = plt.subplots(figsize=(12, 4))

    ax.set_title("Music Server Daily Reliability")

    if not daily_summary:
        ax.text(
            0.5, 0.5,
            "Insufficient monitoring data",
            transform=ax.transAxes,
            ha="center",
            va="center"
        )
        ax.set_axis_off()

    else:
        dates = []
        availability = []
        coverage = []

        for day in sorted(daily_summary):
            date = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
            metrics = summarize_time_metrics(daily_summary[day])

            estimated_availability = metrics["estimated_availability"]
            estimation_coverage = metrics["estimation_coverage"]

            dates.append(date)

            availability.append(
                float("nan")
                if estimated_availability is None
                else estimated_availability
            )

            coverage.append(
                float("nan")
                if estimation_coverage is None
                else estimation_coverage
            )

        ax.plot(
            dates,
            availability,
            color="#22a06b",
            marker="o",
            label="Estimated availability"
        )

        ax.plot(
            dates,
            coverage,
            color="#3683c9",
            marker="s",
            markerfacecolor="none",
            markersize=8,
            linestyle="--",
            label="Estimation coverage"
        )

        locator = mdates.DayLocator(
            interval=max(1, (len(dates) + 6) // 7),
            tz=timezone.utc
        )

        ax.xaxis.set_major_locator(locator)

        ax.xaxis.set_major_formatter(
            mdates.DateFormatter(
                "%Y-%m-%d",
                tz=timezone.utc
            )
        )

        ax.set_xlim(
            dates[0] - timedelta(hours=12),
            dates[-1] + timedelta(hours=12)
        )

        ax.set_xlabel("Date (UTC)")
        ax.set_ylabel("Percentage (%)")
        ax.set_ylim(0, 105)
        ax.set_yticks(range(0, 101, 20))

        ax.grid(axis="y", alpha=0.2)
        ax.legend(loc="lower right")

        fig.autofmt_xdate(rotation=30)

        ax.set_title(
            "Music Server Daily Reliability\n"
            "Percentages based on each day's observed period"
        )

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Generate music server reliability visualizations."
    )

    parser.add_argument(
        "csv_file",
        nargs="?",
        type=Path,
        default=root / "data" / "availability.sample.csv",
        help="Path to the availability CSV file"
    )

    parser.add_argument(
        "--gap-minutes",
        type=positive_int,
        default=45,
        help="Monitoring gap threshold in minutes (default: 45)"
    )

    parser.add_argument(
        "--last-days",
        type=positive_int,
        default=None,
        help="Only analyse checks from the last N days"
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=root / "reports",
        help="Output directory for generated visualizations"
    )

    parser.add_argument(
        "--format",
        choices=["svg", "png"],
        default="svg",
        help="Output image format (default: svg)"
    )

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    # Load and validate the dataset.
    try:
        checks = load_checks(args.csv_file)
    except (OSError, ValueError, csv.Error) as error:
        raise SystemExit(f"Error loading dataset: {error}")

    # Apply the optional date filter.
    if args.last_days is not None:
        checks = filter_recent_checks(checks, args.last_days)

    # Prepare the data required by our visualizations.
    threshold_seconds = args.gap_minutes * 60

    observations = build_observations(checks)
    timeline = build_timeline(observations, threshold_seconds)
    time_summary = estimate_time(observations, threshold_seconds)
    intervals = build_monitoring_intervals(checks)
    daily_summary = summarize_timeline_by_day(timeline)

    # Prepare the output configuration.
    reports_dir = args.output_dir
    extension = args.format

    # Generate the visualizations.
    try:
        reports_dir.mkdir(parents=True, exist_ok=True)

        plot_timeline(
            timeline,
            reports_dir / f"timeline.{extension}"
        )

        plot_time_distribution(
            time_summary,
            reports_dir / f"time_distribution.{extension}"
        )

        plot_monitoring_intervals(
            intervals,
            reports_dir / f"monitoring_intervals.{extension}",
            threshold_seconds
        )

        plot_daily_availability(
            daily_summary,
            reports_dir / f"daily_availability.{extension}"
        )

    except (OSError, ValueError) as error:
        raise SystemExit(f"Error generating visualizations: {error}")

    print(f"Measurements analysed: {len(checks)}")
    print(f"Visualizations saved to: {reports_dir.resolve()}")


if __name__ == "__main__":
    main()
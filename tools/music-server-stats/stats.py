import csv
import argparse
import time
import json
from pathlib import Path
from datetime import datetime
from itertools import pairwise
from datetime import datetime, timezone


EXPECTED_FIELDS = [
    "check_started",
    "first_probe",
    "last_probe",
    "check_finished",
    "maintenance_start",
    "maintenance_end",
    "http_initial",
    "http_final",
    "startup_exit_code"
]


def load_checks(path: Path) -> list[dict]:
    """Load and validate monitoring measurements."""

    checks = []

    with path.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)

        if reader.fieldnames != EXPECTED_FIELDS:
            raise ValueError("Invalid CSV header")

        for check in reader:
            validate_check(check, reader.line_num)
            checks.append(check)

    return checks


def validate_check(check: dict, line_number: int) -> None:
    if set(check) != set(EXPECTED_FIELDS):
        raise ValueError(
            f"Line {line_number}: Invalid fields"
        )

    if any(not isinstance(value, str) for value in check.values()):
        raise ValueError(
            f"Line {line_number}: Missing or invalid field value"
        )

    try:
        timestamps = [
            int(check[field])
            for field in [
                "check_started",
                "first_probe",
                "last_probe",
                "check_finished"
            ]
        ]
    except ValueError:
        raise ValueError(
            f"Line {line_number}: Invalid timestamp"
        )

    if any(timestamp < 0 for timestamp in timestamps):
        raise ValueError(
            f"Line {line_number}: Timestamp cannot be negative"
        )

    if timestamps != sorted(timestamps):
        raise ValueError(
            f"Line {line_number}: Timestamps are not chronological"
        )

    for phase in ["start", "end"]:
        if check[f"maintenance_{phase}"] not in ["0", "1"]:
            raise ValueError(
                f"Line {line_number}: Invalid maintenance state"
            )

    exit_code = check["startup_exit_code"]

    if exit_code != "none":
        try:
            exit_code_int = int(exit_code)
        except ValueError:
            raise ValueError(
                f"Line {line_number}: Invalid exit code"
            )

        if exit_code != str(exit_code_int):
            raise ValueError(
                f"Line {line_number}: Exit code must be canonical"
            )

        if not 0 <= exit_code_int <= 255:
            raise ValueError(
                f"Line {line_number}: Exit code out of bounds"
            )


def is_healthy_http(status: str) -> bool:
    try:
        status_int = int(status)
    except(ValueError, TypeError):
        return False
    
    return (199 < status_int < 400)


def summarize_checks(checks: list[dict]) -> dict:
    summary = {
        "total": len(checks), # tot num measurements
        "maintenance": 0, # num checks during maintenance
        "maintenance_transition": 0, # 
        "initial_healthy": 0, # healthy checks before recovery
        "initial_unhealthy": 0, # unhealthy checks before recovery
        "initial_unknown": 0, # 
        "final_healthy": 0, # // after recovery
        "final_unhealthy": 0, # // after recovery
        "final_unknown": 0 # 
    }

    for check in checks:
        maintenance_state = [
            check["maintenance_start"], 
            check["maintenance_end"]
        ]

        match maintenance_state:
            case ["0", "0"]:
                pass
            case ["1", "1"]:
                summary["maintenance"] += 1
                continue
            case ["0", "1"] | ["1", "0"]:
                summary["maintenance_transition"] += 1
                continue
            case _:
                raise ValueError("Invalid maintenance state")

        for phase in ["initial", "final"]:
            classification = classify_http(check[f"http_{phase}"])
            summary[f"{phase}_{classification}"] += 1

    return summary


def summarize_recoveries(checks: list[dict]) -> dict:
    summary = {
        "requests": 0,
        "startup_completed": 0,
        "deferred": 0,
        "failed": 0,
        "restored": 0,
        "average_recovery_seconds": None
    }

    recovery_times = []

    for check in checks:
        maintenance_state = [
            check["maintenance_start"], 
            check["maintenance_end"]
        ]

        match maintenance_state:
            case ["0", "0"]:
                pass
            case ["1", "1"] | ["0", "1"] | ["1", "0"]:
                continue
            case _:
                raise ValueError("Invalid maintenance state")

        match check["startup_exit_code"]:
            case "none": 
                continue
            case "0":
                summary["startup_completed"] += 1
            case "75":
                summary["deferred"] += 1
            case _:
                summary["failed"] += 1

        summary["requests"] += 1

        if [classify_http(check["http_initial"]), classify_http(check["http_final"])] != ["unhealthy", "healthy"]:
            continue

        summary["restored"] += 1

        try:
            duration = int(check["last_probe"]) - int(check["first_probe"])
        except (ValueError, TypeError):
            continue

        if duration >= 0:
            recovery_times.append(duration)

    if recovery_times:
        summary["average_recovery_seconds"] = (sum(recovery_times) / len(recovery_times))

    return summary


def calculate_success_rate(healthy: int, unhealthy: int) -> float | None:
    total = healthy+unhealthy

    if total == 0:
        return None
    
    return 100*(healthy/(total))


def classify_http(status: str) -> str:
    if (len(status) != 3) or (not status.isascii()) or (not status.isdigit()):
        return "unknown" 
    
    status_int = int(status)

    if is_healthy_http(status):
        return "healthy"
    elif (status_int == 000) or (100 <= status_int <= 599):
        return "unhealthy"
    else:
        return "unknown"


def find_monitoring_gaps(checks: list[dict], threshold_seconds: int = 2700) -> list[dict]:
    monitoring_intervals = build_monitoring_intervals(checks)

    return [interval for interval in monitoring_intervals if interval["duration_seconds"] > threshold_seconds]


def build_observations(checks: list[dict]) -> list[tuple[int, str]]:
    observations = []
    for check in checks:
        match [check["maintenance_start"], check["maintenance_end"]]:
            case ["0", "0"]:
                for phase in [("first", "initial"), ("last", "final")]:
                    observations.append((int((check[f"{phase[0]}_probe"])), classify_http(check[f"http_{phase[1]}"])))
            case ["1", "1"]:
                for phase in ["first", "last"]:
                    observations.append((int((check[f"{phase}_probe"])), "maintenance"))
            case ["0", "1"] | ["1", "0"]:
                for phase in ["first", "last"]:
                    observations.append((int((check[f"{phase}_probe"])), "unknown"))
            case _:
                raise ValueError

    observations.sort(key=lambda observation: observation[0])
    return observations


def estimate_time(observations: list[tuple[int, str]], threshold_seconds: int = 2700) -> dict:
    summary = {
        "healthy_seconds": 0,
        "unhealthy_seconds": 0,
        "maintenance_seconds": 0,
        "unknown_seconds": 0,
        "total_seconds": 0
    }

    timeline = build_timeline(observations, threshold_seconds)

    for interval in timeline:
        duration = interval["duration_seconds"]
        summary[f"{interval["state"]}_seconds"] += duration
        summary["total_seconds"] += duration

    return summary


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "Expected an integer"
        )

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "Value must be greater than zero"
        )

    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyse music server availability statistics."
    )

    parser.add_argument(
        "csv_file",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent
        / "data/availability.sample.csv",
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
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text)"
    )

    return parser.parse_args(argv)


def filter_recent_checks(checks: list[dict], days: int, now: int | None = None) -> list[dict]:
    recent_checks = []
    
    if now is None:
        now = int(time.time())

    cutoff = (now - (days * 86400))

    for check in checks:
        if cutoff <= int(check["check_started"]) <= now:
            recent_checks.append(check)

    return recent_checks


def format_duration(seconds: int | float | None) -> str:
    if seconds is None:
        return "N/A"
    if seconds < 0:
        raise ValueError("Duration cannot be negative")

    seconds = round(seconds)

    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)

    components = [
        f"{value}{unit}"
        for value, unit in [
            (days, "d"),
            (hours, "h"),
            (minutes, "m"),
            (seconds, "s")
        ]
        if value > 0
    ]

    return " ".join(components) or "0s"


def summarize_time_metrics(time_summary: dict) -> dict:
    healthy = time_summary["healthy_seconds"]
    unhealthy = time_summary["unhealthy_seconds"]
    maintenance = time_summary["maintenance_seconds"]
    unknown = time_summary["unknown_seconds"]

    return {
        "estimated_availability": calculate_success_rate(healthy, unhealthy), 
        "estimation_coverage": calculate_success_rate(healthy + unhealthy + maintenance, unknown)
    }


def generate_report(checks: list[dict], threshold_seconds: int = 2700) -> dict:
    report = {
        "health": summarize_checks(checks),
        "initial_success_rate": None,
        "final_success_rate": None,
        "recovery": summarize_recoveries(checks),
        "gaps": find_monitoring_gaps(checks, threshold_seconds),
        "time": estimate_time(build_observations(checks), threshold_seconds),
        "time_metrics": None
    }

    for phase in ["initial", "final"]:
        report[f"{phase}_success_rate"] = calculate_success_rate(
            report["health"][f"{phase}_healthy"],
            report["health"][f"{phase}_unhealthy"]
        )

    report["time_metrics"] = summarize_time_metrics(report["time"])

    return report


def format_percentage(value: float | None) -> str:
    if value is None:
            return "N/A"
    
    return f"{value:.2f}%"


def print_metric(label: str, value: int | float | str) -> None:
    print(f"{label + ':':<37}{value : >14}")


def print_report(report: dict) -> None:
    health = report["health"]
    recovery = report["recovery"]
    gaps = report["gaps"]
    time_summary = report["time"]
    time_metrics = report["time_metrics"]
    
    print("========== MUSIC SERVER RELIABILITY REPORT ==========")

    print("\nHEALTH STATISTICS\n-----------------------------------------------------")
    print_metric("Total measurements", health["total"])
    print_metric("Maintenance checks", health["maintenance"])
    print_metric("Maintenance transitions", health["maintenance_transition"])

    print()

    for phase in ["initial", "final"]:
        print_metric(f"{phase}ly healthy".capitalize(), health[f"{phase}_healthy"])
        print_metric(f"{phase}ly unhealthy".capitalize(), health[f"{phase}_unhealthy"])
        print_metric(f"{phase}ly unknown".capitalize(), health[f"{phase}_unknown"])
        print_metric(f"{phase} success rate".capitalize(), format_percentage(report[f"{phase}_success_rate"]))
        print()

    print("AUTOMATIC RECOVERY\n-----------------------------------------------------")
    print_metric("Recovery requests", recovery["requests"])
    print_metric("Startup completed", recovery["startup_completed"])
    print_metric("Deferred attempts", recovery["deferred"])
    print_metric("Failed attempts", recovery["failed"])
    print_metric("Observed restorations", recovery["restored"])
    print_metric("Average observed recovery time", format_duration(recovery["average_recovery_seconds"]))

    print("\nMONITORING\n-----------------------------------------------------")
    print_metric("Monitoring gaps detected", len(gaps))
    for index, gap in enumerate(gaps, start=1):
        start = datetime.fromtimestamp(gap["start"])
        end = datetime.fromtimestamp(gap["end"])
        duration = format_duration(gap["duration_seconds"])

        print(f"\nGap {index}:")
        print(f"{'    Start: ':<14}{start:%Y-%m-%d %H:%M:%S}")
        print(f"{'    End: ':<14}{end:%Y-%m-%d %H:%M:%S}")
        print(f"{'    Duration: ':<14}{duration}")

    print("\nESTIMATED TIME STATISTICS\n-----------------------------------------------------")
    print_metric("Observed period", format_duration(time_summary["total_seconds"]))
    for state in ["healthy", "unhealthy", "maintenance", "unknown"]:
        print_metric(f"{state} time".capitalize(), format_duration(time_summary[f"{state}_seconds"]))

    print()

    print_metric("Estimated availability", format_percentage(time_metrics["estimated_availability"]))
    print_metric("Estimation coverage", format_percentage(time_metrics["estimation_coverage"]))


def print_json_report(report: dict) -> None:
    print(json.dumps(report, indent=4))


def build_timeline(observations: list[tuple[int, str]], threshold_seconds: int = 2700) -> list[dict]:
    timeline = []

    for current, following in pairwise(observations):

        start = current[0]
        end = following[0]
        duration = (end - start)
        if duration == 0:
            continue

        if ((duration > threshold_seconds) or (following[1] != current[1])):
            classification = "unknown"
        else:
            classification = current[1]
        
        timeline.append({
            "start" : start,
            "end" : end,
            "duration_seconds" : duration,
            "state" : classification
        })
    
    return timeline


def build_monitoring_intervals(checks: list[dict]) -> list[dict]:
    monitoring_intervals = []
    
    timestamps = sorted(int(check["check_started"]) for check in checks)

    for current, following in pairwise(timestamps):
        monitoring_intervals.append({
            "start": current,
            "end": following,
            "duration_seconds": following - current
        })

    return monitoring_intervals


def summarize_timeline_by_day(timeline: list[dict]) -> dict:
    timeline_summary = {}

    for interval in timeline:
        start = interval["start"]
        end = interval["end"]
        state = interval["state"]

        while start < end:
            date = datetime.fromtimestamp(
                start, tz=timezone.utc
            ).date().isoformat()

            next_midnight = (start // 86400 + 1) * 86400

            segment_end = min(end, next_midnight)
            duration = segment_end - start

            if date not in timeline_summary:
                timeline_summary[date] = {
                    "healthy_seconds": 0,
                    "unhealthy_seconds": 0,
                    "maintenance_seconds": 0,
                    "unknown_seconds": 0,
                    "total_seconds": 0
                }

            day_summary = timeline_summary[date]

            day_summary[f"{state}_seconds"] += duration
            day_summary["total_seconds"] += duration

            start = segment_end

    return timeline_summary


def main():
    args = parse_args()

    try:
        checks = load_checks(args.csv_file)
    except (OSError, ValueError, csv.Error) as error:
        raise SystemExit(f"Error: {error}")

    if args.last_days is not None:
        checks = filter_recent_checks(checks, args.last_days)

    threshold_seconds = args.gap_minutes * 60

    report = generate_report(checks, threshold_seconds)

    if args.format == "json":
        print_json_report(report)
    else:
        print_report(report)


if __name__ == "__main__":
    main()

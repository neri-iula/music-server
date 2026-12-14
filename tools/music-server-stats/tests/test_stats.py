import unittest
import json
from pathlib import Path
from io import StringIO
from contextlib import redirect_stdout

from stats import (
    load_checks,
    is_healthy_http,
    classify_http,
    summarize_checks,
    summarize_recoveries,
    calculate_success_rate,
    find_monitoring_gaps,
    build_observations,
    estimate_time,
    validate_check, 
    filter_recent_checks, 
    format_duration,
    summarize_time_metrics, 
    generate_report, 
    format_percentage,
    print_report,
    print_json_report, 
    build_timeline,
    build_monitoring_intervals,
    summarize_timeline_by_day
)


SAMPLE_PATH = (
    Path(__file__).resolve().parent.parent
    / "data/availability.sample.csv"
)


class TestHTTPClassification(unittest.TestCase):

    def test_healthy_http(self):
        for status in ["200", "302", "399"]:
            with self.subTest(status=status):
                self.assertTrue(is_healthy_http(status))

    def test_healthy(self):
        for status in ["200", "302", "399"]:
            with self.subTest(status=status):
                self.assertEqual(
                    classify_http(status), "healthy"
                )

    def test_unhealthy(self):
        for status in ["000", "100", "404", "500", "599"]:
            with self.subTest(status=status):
                self.assertEqual(
                    classify_http(status), "unhealthy"
                )

    def test_unknown(self):
        statuses = [
            "unknown", "", "abc", "999", "-1",
            "30", "+302", "001", "099", "600", "²00"
        ]

        for status in statuses:
            with self.subTest(status=status):
                self.assertEqual(
                    classify_http(status), "unknown"
                )


class TestSuccessRate(unittest.TestCase):

    def test_normal_rates(self):
        self.assertEqual(calculate_success_rate(3, 2), 60.0)
        self.assertEqual(calculate_success_rate(4, 1), 80.0)

    def test_all_healthy(self):
        self.assertEqual(calculate_success_rate(5, 0), 100.0)

    def test_all_unhealthy(self):
        self.assertEqual(calculate_success_rate(0, 5), 0.0)

    def test_empty_dataset(self):
        self.assertIsNone(calculate_success_rate(0, 0))


class TestHealthStatistics(unittest.TestCase):

    def test_sample_dataset(self):
        checks = load_checks(SAMPLE_PATH)

        self.assertEqual(summarize_checks(checks), {
            "total": 6,
            "maintenance": 1,
            "maintenance_transition": 0,
            "initial_healthy": 3,
            "initial_unhealthy": 2,
            "initial_unknown": 0,
            "final_healthy": 4,
            "final_unhealthy": 1,
            "final_unknown": 0
        })

    def test_maintenance_transition(self):
        checks = [{
            "maintenance_start": "0",
            "maintenance_end": "1",
            "http_initial": "302",
            "http_final": "000"
        }]

        summary = summarize_checks(checks)

        self.assertEqual(summary["maintenance_transition"], 1)
        self.assertEqual(summary["initial_healthy"], 0)
        self.assertEqual(summary["final_unhealthy"], 0)

    def test_unknown_measurement(self):
        checks = [{
            "maintenance_start": "0",
            "maintenance_end": "0",
            "http_initial": "unknown",
            "http_final": "302"
        }]

        summary = summarize_checks(checks)

        self.assertEqual(summary["initial_unknown"], 1)
        self.assertEqual(summary["final_healthy"], 1)


class TestRecoveryStatistics(unittest.TestCase):

    def test_sample_dataset(self):
        checks = load_checks(SAMPLE_PATH)

        self.assertEqual(summarize_recoveries(checks), {
            "requests": 2,
            "startup_completed": 1,
            "deferred": 1,
            "failed": 0,
            "restored": 1,
            "average_recovery_seconds": 15.0
        })

    def test_empty_dataset(self):
        self.assertEqual(summarize_recoveries([]), {
            "requests": 0,
            "startup_completed": 0,
            "deferred": 0,
            "failed": 0,
            "restored": 0,
            "average_recovery_seconds": None
        })


class TestMonitoringGaps(unittest.TestCase):

    def setUp(self):
        self.test_checks = [
            {"check_started": "7401"},
            {"check_started": "1000"},
            {"check_started": "4600"},
            {"check_started": "1900"}
        ]

    def test_sample_dataset(self):
        checks = load_checks(SAMPLE_PATH)
        self.assertEqual(find_monitoring_gaps(checks), [])

    def test_unsorted_timestamps(self):
        self.assertEqual(find_monitoring_gaps(self.test_checks), [
            {
                "start": 4600,
                "end": 7401,
                "duration_seconds": 2801
            }
        ])

    def test_custom_threshold(self):
        self.assertEqual(
            find_monitoring_gaps(
                self.test_checks,
                threshold_seconds=3600
            ),
            []
        )

    def test_empty_dataset(self):
        self.assertEqual(find_monitoring_gaps([]), [])

    def test_single_measurement(self):
        self.assertEqual(find_monitoring_gaps([
            {"check_started": "1000"}
        ]), [])

    def test_duplicate_timestamps(self):
        self.assertEqual(find_monitoring_gaps([
            {"check_started": "1000"},
            {"check_started": "1000"}
        ]), [])


class TestObservations(unittest.TestCase):

    def test_return_type(self):
        checks = load_checks(SAMPLE_PATH)
        observations = build_observations(checks)

        self.assertIsInstance(observations, list)

    def test_observation_count(self):
        checks = load_checks(SAMPLE_PATH)
        observations = build_observations(checks)

        self.assertEqual(len(observations), 2 * len(checks))

    def test_timestamp_type(self):
        checks = load_checks(SAMPLE_PATH)
        observations = build_observations(checks)

        for timestamp, state in observations:
            self.assertIsInstance(timestamp, int)

    def test_chronological_order(self):
        checks = load_checks(SAMPLE_PATH)
        observations = build_observations(checks)

        timestamps = [observation[0] for observation in observations]

        self.assertEqual(timestamps, sorted(timestamps))

    def test_empty_dataset(self):
        self.assertEqual(build_observations([]), [])


class TestTimeEstimation(unittest.TestCase):

    def test_synthetic_dataset(self):
        observations = [
            (1000, "healthy"),
            (1900, "healthy"),
            (2800, "unhealthy"),
            (3700, "unhealthy"),
            (4600, "healthy"),
            (8200, "healthy"),
            (9100, "maintenance"),
            (10000, "maintenance")
        ]

        self.assertEqual(estimate_time(observations), {
            "healthy_seconds": 900,
            "unhealthy_seconds": 900,
            "maintenance_seconds": 900,
            "unknown_seconds": 6300,
            "total_seconds": 9000
        })

    def test_empty_dataset(self):
        self.assertEqual(estimate_time([]), {
            "healthy_seconds": 0,
            "unhealthy_seconds": 0,
            "maintenance_seconds": 0,
            "unknown_seconds": 0,
            "total_seconds": 0
        })

    def test_threshold_boundary(self):
        observations = [
            (1000, "healthy"),
            (3700, "healthy")
        ]

        summary = estimate_time(observations)

        self.assertEqual(summary["healthy_seconds"], 2700)
        self.assertEqual(summary["unknown_seconds"], 0)


class TestValidation(unittest.TestCase):

    def setUp(self):
        self.valid_check = {
            "check_started": "1000",
            "first_probe": "1001",
            "last_probe": "1015",
            "check_finished": "1016",
            "maintenance_start": "0",
            "maintenance_end": "0",
            "http_initial": "000",
            "http_final": "302",
            "startup_exit_code": "0"
        }

    def test_valid_measurement(self):
        self.assertIsNone(
            validate_check(self.valid_check, 1)
        )

    def test_invalid_maintenance(self):
        check = self.valid_check.copy()
        check["maintenance_start"] = "2"

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_missing_field(self):
        check = self.valid_check.copy()
        del check["startup_exit_code"]

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_extra_field(self):
        check = self.valid_check.copy()
        check["unexpected"] = "value"

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_missing_value(self):
        check = self.valid_check.copy()
        check["startup_exit_code"] = None

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_negative_timestamp(self):
        check = self.valid_check.copy()
        check["check_started"] = "-1000"

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_invalid_timestamp(self):
        check = self.valid_check.copy()
        check["check_started"] = "abc"

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_timestamp_order(self):
        check = self.valid_check.copy()
        check["last_probe"] = "999"

        with self.assertRaises(ValueError):
            validate_check(check, 2)

    def test_numeric_timestamp_order(self):
        check = self.valid_check.copy()

        check["check_started"] = "9"
        check["first_probe"] = "10"
        check["last_probe"] = "11"
        check["check_finished"] = "12"

        self.assertIsNone(validate_check(check, 2))

    def test_invalid_exit_codes(self):
        for code in ["abc", "-1", "256", "075", "+75", ""]:
            with self.subTest(code=code):
                check = self.valid_check.copy()
                check["startup_exit_code"] = code

                with self.assertRaises(ValueError):
                    validate_check(check, 2)

    def test_unknown_http(self):
        check = self.valid_check.copy()
        check["http_initial"] = "unknown"

        self.assertIsNone(validate_check(check, 2))


class TestIntegration(unittest.TestCase):

    def test_full_time_analysis(self):
        checks = load_checks(SAMPLE_PATH)
        observations = build_observations(checks)
        summary = estimate_time(observations)

        self.assertEqual(summary, {
            "healthy_seconds": 41,
            "unhealthy_seconds": 9,
            "maintenance_seconds": 0,
            "unknown_seconds": 3573,
            "total_seconds": 3623
        })

    def test_time_invariant(self):
        checks = load_checks(SAMPLE_PATH)
        summary = estimate_time(build_observations(checks))

        self.assertEqual(
            summary["total_seconds"],
            summary["healthy_seconds"]
            + summary["unhealthy_seconds"]
            + summary["maintenance_seconds"]
            + summary["unknown_seconds"]
        )


class TestDateFiltering(unittest.TestCase):

    def setUp(self):
        self.test_checks = [
            {"check_started": "1000"},
            {"check_started": "13600"},
            {"check_started": "20000"},
            {"check_started": "100000"},
            {"check_started": "110000"}
        ]

    def test_recent_checks(self):
        result = filter_recent_checks(
            self.test_checks,
            days=1,
            now=100000
        )

        self.assertEqual(result, [
            {"check_started": "13600"},
            {"check_started": "20000"},
            {"check_started": "100000"}
        ])

    def test_empty_dataset(self):
        self.assertEqual(
            filter_recent_checks([], days=1, now=100000),
            []
        )

    def test_future_measurements(self):
        checks = [
            {"check_started": "110000"},
            {"check_started": "120000"}
        ]

        self.assertEqual(
            filter_recent_checks(checks, days=1, now=100000),
            []
        )

    def test_old_measurements(self):
        checks = [
            {"check_started": "1000"},
            {"check_started": "2000"}
        ]

        self.assertEqual(
            filter_recent_checks(checks, days=1, now=100000),
            []
        )

    def test_original_list_unchanged(self):
        original = [check.copy() for check in self.test_checks]

        filter_recent_checks(
            self.test_checks,
            days=1,
            now=100000
        )

        self.assertEqual(self.test_checks, original)


class TestDurationFormatting(unittest.TestCase):

    def test_missing_duration(self):
        self.assertEqual(format_duration(None), "N/A")

    def test_zero(self):
        self.assertEqual(format_duration(0), "0s")

    def test_seconds(self):
        self.assertEqual(format_duration(45), "45s")

    def test_rounding(self):
        self.assertEqual(format_duration(15.7), "16s")

    def test_minutes(self):
        self.assertEqual(format_duration(90), "1m 30s")

    def test_hours(self):
        self.assertEqual(format_duration(3661), "1h 1m 1s")

    def test_days(self):
        self.assertEqual(
            format_duration(211195),
            "2d 10h 39m 55s"
        )

    def test_zero_components(self):
        self.assertEqual(format_duration(3600), "1h")
        self.assertEqual(format_duration(86401), "1d 1s")

    def test_negative_duration(self):
        with self.assertRaises(ValueError):
            format_duration(-1)

        with self.assertRaises(ValueError):
            format_duration(-0.2)

    def test_fractional_zero(self):
        self.assertEqual(format_duration(0.2), "0s")

    def test_rounding_into_next_minute(self):
        self.assertEqual(format_duration(59.9), "1m")

    def test_rounding_into_next_hour(self):
        self.assertEqual(format_duration(3599.9), "1h")

    def test_rounding_into_next_day(self):
        self.assertEqual(format_duration(86399.9), "1d")


class TestTimeMetrics(unittest.TestCase):

    def make_summary(self, healthy=0, unhealthy=0,
                     maintenance=0, unknown=0):
        return {
            "healthy_seconds": healthy,
            "unhealthy_seconds": unhealthy,
            "maintenance_seconds": maintenance,
            "unknown_seconds": unknown,
            "total_seconds": (
                healthy + unhealthy + maintenance + unknown
            )
        }

    def test_all_healthy(self):
        result = summarize_time_metrics(
            self.make_summary(healthy=3600)
        )

        self.assertEqual(result["estimated_availability"], 100)
        self.assertEqual(result["estimation_coverage"], 100)

    def test_all_unhealthy(self):
        result = summarize_time_metrics(
            self.make_summary(unhealthy=3600)
        )

        self.assertEqual(result["estimated_availability"], 0)
        self.assertEqual(result["estimation_coverage"], 100)

    def test_mixed_states(self):
        result = summarize_time_metrics(
            self.make_summary(
                healthy=1800,
                unhealthy=600,
                maintenance=600,
                unknown=600
            )
        )

        self.assertAlmostEqual(
            result["estimated_availability"], 75
        )
        self.assertAlmostEqual(
            result["estimation_coverage"], 83.3333333333
        )

    def test_all_unknown(self):
        result = summarize_time_metrics(
            self.make_summary(unknown=3600)
        )

        self.assertIsNone(result["estimated_availability"])
        self.assertEqual(result["estimation_coverage"], 0)

    def test_all_maintenance(self):
        result = summarize_time_metrics(
            self.make_summary(maintenance=3600)
        )

        self.assertIsNone(result["estimated_availability"])
        self.assertEqual(result["estimation_coverage"], 100)

    def test_empty_dataset(self):
        result = summarize_time_metrics(self.make_summary())

        self.assertIsNone(result["estimated_availability"])
        self.assertIsNone(result["estimation_coverage"])


class TestPercentageFormatting(unittest.TestCase):

    def test_missing_value(self):
        self.assertEqual(format_percentage(None), "N/A")

    def test_zero(self):
        self.assertEqual(format_percentage(0), "0.00%")

    def test_full_percentage(self):
        self.assertEqual(format_percentage(100), "100.00%")

    def test_rounding(self):
        self.assertEqual(format_percentage(82.12345), "82.12%")
        self.assertEqual(format_percentage(100 / 3), "33.33%")


class TestReportGeneration(unittest.TestCase):

    def setUp(self):
        self.checks = load_checks(
            Path(__file__).resolve().parent.parent
            / "data"
            / "availability.sample.csv"
        )

    def test_sample_report(self):
        report = generate_report(self.checks)

        self.assertEqual(report["health"]["total"], 6)
        self.assertAlmostEqual(report["initial_success_rate"], 60)
        self.assertAlmostEqual(report["final_success_rate"], 80)
        self.assertEqual(report["recovery"]["requests"], 2)
        self.assertEqual(report["recovery"]["restored"], 1)
        self.assertEqual(report["gaps"], [])
        self.assertEqual(report["time"]["total_seconds"], 3623)

        self.assertAlmostEqual(
            report["time_metrics"]["estimated_availability"],
            82
        )

        self.assertAlmostEqual(
            report["time_metrics"]["estimation_coverage"],
            100 * 50 / 3623
        )

    def test_empty_report(self):
        report = generate_report([])

        self.assertEqual(report["health"]["total"], 0)
        self.assertIsNone(report["initial_success_rate"])
        self.assertIsNone(report["final_success_rate"])
        self.assertEqual(report["gaps"], [])
        self.assertEqual(report["time"]["total_seconds"], 0)

        self.assertIsNone(
            report["time_metrics"]["estimated_availability"]
        )

        self.assertIsNone(
            report["time_metrics"]["estimation_coverage"]
        )

    def test_custom_threshold(self):
        report = generate_report(
            self.checks,
            threshold_seconds=1
        )

        self.assertGreater(len(report["gaps"]), 0)
        self.assertEqual(report["time"]["healthy_seconds"], 0)
        self.assertEqual(report["time"]["unknown_seconds"], 3623)


class TestReportPrinting(unittest.TestCase):

    def setUp(self):
        self.checks = load_checks(
            Path(__file__).resolve().parent.parent
            / "data"
            / "availability.sample.csv"
        )

    def test_sample_report(self):
        report = generate_report(self.checks)
        buffer = StringIO()

        with redirect_stdout(buffer):
            print_report(report)

        output = buffer.getvalue()

        self.assertIn("HEALTH STATISTICS", output)
        self.assertIn("AUTOMATIC RECOVERY", output)
        self.assertIn("MONITORING", output)
        self.assertIn("ESTIMATED TIME STATISTICS", output)
        self.assertIn("60.00%", output)
        self.assertIn("80.00%", output)
        self.assertIn("82.00%", output)
        self.assertIn("1.38%", output)
        self.assertIn("59m 33s", output)

    def test_empty_report(self):
        buffer = StringIO()

        with redirect_stdout(buffer):
            print_report(generate_report([]))

        output = buffer.getvalue()

        self.assertIn("N/A", output)
        self.assertIn("0s", output)

    def test_report_with_gaps(self):
        report = generate_report(
            self.checks,
            threshold_seconds=1
        )

        buffer = StringIO()

        with redirect_stdout(buffer):
            print_report(report)

        output = buffer.getvalue()

        self.assertIn("Gap 1:", output)
        self.assertIn("Start:", output)
        self.assertIn("End:", output)
        self.assertIn("Duration:", output)
        self.assertNotIn(":<14", output)


class TestJSONExport(unittest.TestCase):

    def setUp(self):
        self.checks = load_checks(
            Path(__file__).resolve().parent.parent
            / "data"
            / "availability.sample.csv"
        )

    def test_valid_json(self):
        report = generate_report(self.checks)
        buffer = StringIO()

        with redirect_stdout(buffer):
            print_json_report(report)

        decoded = json.loads(buffer.getvalue())

        self.assertEqual(decoded, report)

    def test_empty_report(self):
        report = generate_report([])
        buffer = StringIO()

        with redirect_stdout(buffer):
            print_json_report(report)

        decoded = json.loads(buffer.getvalue())

        self.assertEqual(decoded, report)
        self.assertIsNone(decoded["initial_success_rate"])
        self.assertIsNone(decoded["final_success_rate"])

    def test_numeric_types(self):
        report = generate_report(self.checks)
        buffer = StringIO()

        with redirect_stdout(buffer):
            print_json_report(report)

        decoded = json.loads(buffer.getvalue())

        self.assertIsInstance(decoded["health"]["total"], int)
        self.assertIsInstance(decoded["initial_success_rate"], float)
        self.assertIsInstance(decoded["gaps"], list)


class TestTimeline(unittest.TestCase):

    def test_empty_observations(self):
        self.assertEqual(build_timeline([]), [])

    def test_single_observation(self):
        self.assertEqual(
            build_timeline([(1000, "healthy")]),
            []
        )

    def test_healthy_interval(self):
        observations = [
            (1000, "healthy"),
            (1900, "healthy")
        ]

        self.assertEqual(build_timeline(observations), [
            {
                "start": 1000,
                "end": 1900,
                "duration_seconds": 900,
                "state": "healthy"
            }
        ])

    def test_state_transition(self):
        observations = [
            (1000, "healthy"),
            (1900, "unhealthy")
        ]

        timeline = build_timeline(observations)

        self.assertEqual(timeline[0]["state"], "unknown")

    def test_monitoring_gap(self):
        observations = [
            (1000, "healthy"),
            (4600, "healthy")
        ]

        timeline = build_timeline(observations)

        self.assertEqual(timeline[0]["state"], "unknown")
        self.assertEqual(timeline[0]["duration_seconds"], 3600)

    def test_threshold_boundary(self):
        observations = [
            (1000, "healthy"),
            (3700, "healthy")
        ]

        timeline = build_timeline(observations)

        self.assertEqual(timeline[0]["state"], "healthy")

    def test_duplicate_timestamps(self):
        observations = [
            (1000, "healthy"),
            (1000, "healthy")
        ]

        self.assertEqual(build_timeline(observations), [])

    def test_maintenance(self):
        observations = [
            (1000, "maintenance"),
            (1900, "maintenance")
        ]

        timeline = build_timeline(observations)

        self.assertEqual(timeline[0]["state"], "maintenance")

    def test_total_duration(self):
        observations = [
            (1000, "healthy"),
            (1900, "healthy"),
            (2800, "unhealthy"),
            (3700, "unhealthy"),
            (4600, "healthy")
        ]

        timeline = build_timeline(observations)

        self.assertEqual(
            sum(interval["duration_seconds"]
                for interval in timeline),
            3600
        )


class TestMonitoringIntervals(unittest.TestCase):

    def test_empty_dataset(self):
        self.assertEqual(build_monitoring_intervals([]), [])

    def test_single_measurement(self):
        self.assertEqual(
            build_monitoring_intervals([
                {"check_started": "1000"}
            ]),
            []
        )

    def test_normal_intervals(self):
        checks = [
            {"check_started": "1000"},
            {"check_started": "1900"},
            {"check_started": "2800"}
        ]

        self.assertEqual(
            build_monitoring_intervals(checks),
            [
                {
                    "start": 1000,
                    "end": 1900,
                    "duration_seconds": 900
                },
                {
                    "start": 1900,
                    "end": 2800,
                    "duration_seconds": 900
                }
            ]
        )

    def test_unsorted_timestamps(self):
        checks = [
            {"check_started": "2800"},
            {"check_started": "1000"},
            {"check_started": "1900"}
        ]

        intervals = build_monitoring_intervals(checks)

        self.assertEqual(
            [i["duration_seconds"] for i in intervals],
            [900, 900]
        )

    def test_duplicate_timestamps(self):
        checks = [
            {"check_started": "1000"},
            {"check_started": "1000"}
        ]

        self.assertEqual(
            build_monitoring_intervals(checks),
            [{
                "start": 1000,
                "end": 1000,
                "duration_seconds": 0
            }]
        )

    def test_long_interval(self):
        checks = [
            {"check_started": "1000"},
            {"check_started": "4600"}
        ]

        intervals = build_monitoring_intervals(checks)

        self.assertEqual(
            intervals[0]["duration_seconds"],
            3600
        )


class TestDailySummary(unittest.TestCase):

    def make_interval(self, start, end, state="healthy"):
        return {
            "start": start,
            "end": end,
            "duration_seconds": end - start,
            "state": state
        }

    def test_empty_timeline(self):
        self.assertEqual(summarize_timeline_by_day([]), {})

    def test_single_day(self):
        timeline = [
            self.make_interval(1000, 1900)
        ]

        result = summarize_timeline_by_day(timeline)

        self.assertEqual(result, {
            "1970-01-01": {
                "healthy_seconds": 900,
                "unhealthy_seconds": 0,
                "maintenance_seconds": 0,
                "unknown_seconds": 0,
                "total_seconds": 900
            }
        })

    def test_multiple_intervals_same_day(self):
        timeline = [
            self.make_interval(1000, 1900),
            self.make_interval(1900, 2800, "unhealthy"),
            self.make_interval(2800, 3700)
        ]

        result = summarize_timeline_by_day(timeline)
        day = result["1970-01-01"]

        self.assertEqual(day["healthy_seconds"], 1800)
        self.assertEqual(day["unhealthy_seconds"], 900)
        self.assertEqual(day["total_seconds"], 2700)

    def test_crossing_midnight(self):
        timeline = [
            self.make_interval(85800, 87000)
        ]

        result = summarize_timeline_by_day(timeline)

        self.assertEqual(
            result["1970-01-01"]["healthy_seconds"], 600
        )
        self.assertEqual(
            result["1970-01-02"]["healthy_seconds"], 600
        )

    def test_multiple_days(self):
        timeline = [
            self.make_interval(85800, 173400, "unknown")
        ]

        result = summarize_timeline_by_day(timeline)

        self.assertEqual(
            result["1970-01-01"]["unknown_seconds"], 600
        )
        self.assertEqual(
            result["1970-01-02"]["unknown_seconds"], 86400
        )
        self.assertEqual(
            result["1970-01-03"]["unknown_seconds"], 600
        )

    def test_exact_midnight(self):
        timeline = [
            self.make_interval(85800, 86400)
        ]

        result = summarize_timeline_by_day(timeline)

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result["1970-01-01"]["total_seconds"], 600
        )

    def test_duration_preserved(self):
        timeline = [
            self.make_interval(1000, 85800, "healthy"),
            self.make_interval(85800, 87000, "unknown"),
            self.make_interval(87000, 87900, "unhealthy")
        ]

        result = summarize_timeline_by_day(timeline)

        self.assertEqual(
            sum(day["total_seconds"] for day in result.values()),
            sum(interval["duration_seconds"] for interval in timeline)
        )


if __name__ == "__main__":
    unittest.main()

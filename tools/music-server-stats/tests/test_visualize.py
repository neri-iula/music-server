import unittest
import math
import tempfile
import xml.etree.ElementTree as ET

from pathlib import Path
from unittest.mock import patch
from importlib.util import find_spec
from io import StringIO
from contextlib import redirect_stderr

from stats import (
    load_checks,
    build_observations,
    build_timeline,
    estimate_time,
    build_monitoring_intervals,
    summarize_timeline_by_day
)

HAS_MATPLOTLIB = find_spec("matplotlib") is not None

if HAS_MATPLOTLIB:
    import matplotlib

    matplotlib.use("Agg")

    import matplotlib.pyplot as plt

    from visualize import (
        plot_timeline,
        plot_time_distribution,
        plot_monitoring_intervals,
        plot_daily_availability,
        parse_args,
        main
    )

@unittest.skipUnless(HAS_MATPLOTLIB, "Matplotlib not installed")
class TestVisualizations(unittest.TestCase):

    def setUp(self):
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        self.output_dir = Path(temporary_dir.name)

        self.checks = load_checks(
            Path(__file__).resolve().parent.parent
            / "data"
            / "availability.sample.csv"
        )

        self.observations = build_observations(self.checks)
        self.timeline = build_timeline(self.observations)
        self.time_summary = estimate_time(self.observations)
        self.intervals = build_monitoring_intervals(self.checks)
        self.daily_summary = summarize_timeline_by_day(self.timeline)

    def assert_valid_svg(self, path):
        self.assertTrue(path.is_file())
        self.assertGreater(path.stat().st_size, 0)

        root = ET.parse(path).getroot()

        self.assertEqual(
            root.tag,
            "{http://www.w3.org/2000/svg}svg"
        )

    def test_sample_exports(self):
        cases = [
            (plot_timeline, self.timeline, "timeline.svg"),
            (plot_time_distribution, self.time_summary, "distribution.svg"),
            (plot_monitoring_intervals, self.intervals, "intervals.svg"),
            (plot_daily_availability, self.daily_summary, "daily.svg")
        ]

        for plot_function, data, filename in cases:
            with self.subTest(filename=filename):
                path = self.output_dir / filename

                plot_function(data, path)

                self.assert_valid_svg(path)

    def render_plot(self, plot_function, data):
        fig, ax = plt.subplots()
        self.addCleanup(plt.close, fig)

        path = self.output_dir / "test.svg"

        with patch(
            "visualize.plt.subplots",
            return_value=(fig, ax)
        ):
            plot_function(data, path)

        self.assert_valid_svg(path)

        return ax

    def test_daily_availability_data(self):
        ax = self.render_plot(
            plot_daily_availability,
            self.daily_summary
        )

        self.assertEqual(len(ax.lines), 2)

        availability = ax.lines[0].get_ydata()
        coverage = ax.lines[1].get_ydata()

        self.assertEqual(len(availability), 1)
        self.assertEqual(len(coverage), 1)

        self.assertAlmostEqual(availability[0], 82.0)
        self.assertAlmostEqual(coverage[0], 100 * 50 / 3623)

    def test_time_distribution_data(self):
        ax = self.render_plot(
            plot_time_distribution,
            self.time_summary
        )

        widths = [
            bar.get_width()
            for bar in ax.patches
        ]

        expected = [
            100 * 41 / 3623,
            100 * 9 / 3623,
            0,
            100 * 3573 / 3623
        ]

        self.assertEqual(len(widths), 4)

        for actual, expected_value in zip(widths, expected):
            self.assertAlmostEqual(actual, expected_value)

        self.assertAlmostEqual(sum(widths), 100)

    def test_monitoring_interval_data(self):
        ax = self.render_plot(
            plot_monitoring_intervals,
            self.intervals
        )

        points = ax.collections[0].get_offsets()

        self.assertEqual(len(points), 5)

        for point, interval in zip(points, self.intervals):
            self.assertAlmostEqual(
                float(point[1]),
                interval["duration_seconds"] / 60
            )

    def test_empty_visualizations(self):
        cases = [
            (plot_timeline, []),
            (plot_time_distribution, estimate_time([])),
            (plot_monitoring_intervals, []),
            (plot_daily_availability, {})
        ]

        for plot_function, data in cases:
            with self.subTest(function=plot_function.__name__):
                ax = self.render_plot(plot_function, data)

                messages = [
                    text.get_text()
                    for text in ax.texts
                ]

                self.assertIn(
                    "Insufficient monitoring data",
                    messages
                )

    def test_zero_and_missing_availability(self):
        daily_summary = {
            "2026-12-08": {
                "healthy_seconds": 0,
                "unhealthy_seconds": 0,
                "maintenance_seconds": 0,
                "unknown_seconds": 86400,
                "total_seconds": 86400
            },
            "2026-12-07": {
                "healthy_seconds": 0,
                "unhealthy_seconds": 86400,
                "maintenance_seconds": 0,
                "unknown_seconds": 0,
                "total_seconds": 86400
            }
        }

        ax = self.render_plot(
            plot_daily_availability,
            daily_summary
        )

        availability = ax.lines[0].get_ydata()
        coverage = ax.lines[1].get_ydata()

        self.assertEqual(availability[0], 0)
        self.assertTrue(math.isnan(availability[1]))

        self.assertEqual(coverage[0], 100)
        self.assertEqual(coverage[1], 0)

    def test_default_arguments(self):
        args = parse_args([])

        self.assertEqual(args.csv_file.name, "availability.sample.csv")
        self.assertEqual(args.output_dir.name, "reports")
        self.assertEqual(args.format, "svg")
        self.assertEqual(args.gap_minutes, 45)
        self.assertIsNone(args.last_days)

    def test_custom_arguments(self):
        args = parse_args([
            "custom.csv",
            "--last-days", "7",
            "--gap-minutes", "30",
            "--output-dir", "custom_reports",
            "--format", "png"
        ])

        self.assertEqual(args.csv_file, Path("custom.csv"))
        self.assertEqual(args.last_days, 7)
        self.assertEqual(args.gap_minutes, 30)
        self.assertEqual(args.output_dir, Path("custom_reports"))
        self.assertEqual(args.format, "png")

    def test_invalid_arguments(self):
        invalid_cases = [
            ["--gap-minutes", "0"],
            ["--last-days", "-1"],
            ["--format", "pdf"]
        ]

        for arguments in invalid_cases:
            with self.subTest(arguments=arguments):
                with redirect_stderr(StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        parse_args(arguments)

                self.assertEqual(error.exception.code, 2)

    def test_cli_svg_export(self):
        output_dir = self.output_dir / "svg_reports"

        main([
            "--output-dir", str(output_dir),
            "--format", "svg"
        ])

        expected_files = [
            "timeline.svg",
            "time_distribution.svg",
            "monitoring_intervals.svg",
            "daily_availability.svg"
        ]

        for filename in expected_files:
            self.assert_valid_svg(output_dir / filename)

    def test_cli_png_export(self):
        output_dir = self.output_dir / "png_reports"

        main([
            "--output-dir", str(output_dir),
            "--format", "png"
        ])

        expected_files = [
            "timeline.png",
            "time_distribution.png",
            "monitoring_intervals.png",
            "daily_availability.png"
        ]

        for filename in expected_files:
            path = output_dir / filename

            self.assertTrue(path.is_file())
            self.assertEqual(
                path.read_bytes()[:8],
                b"\x89PNG\r\n\x1a\n"
            )
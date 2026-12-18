"""Offline regression tests for the Termux scripts.

Run on Linux with Bash, flock, and Python 3; no Android, root, server,
or network access is needed. External service commands are mocked.
"""
import csv
import fcntl
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Synthetic identifiers only; the curl mock never connects to any network.
HEARTBEAT_URL = "https://hc-ping.com/00000000-0000-0000-0000-000000000001"
NAVIDROME_URL = "https://hc-ping.com/00000000-0000-0000-0000-000000000002"


class TestServerScripts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.state = self.home / ".local/state"
        self.state.mkdir(parents=True)
        self.card = self.home / "card"
        (self.card / "Music").mkdir(parents=True)
        self.config = self.home / ".config/music-server/server.conf"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(
            f"SDCARD_ROOT={shlex.quote(str(self.card))}\nSERVER_PORT=4533\n"
        )
        self.common = self.home / ".local/lib/music-server/common.sh"
        self.common.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "lib/common.sh", self.common)

        self.bin = self.home / "mock-bin"
        self.bin.mkdir()
        self.env = os.environ.copy()
        self.env.update(
            HOME=str(self.home),
            PATH=f"{self.bin}:{os.environ['PATH']}",
            MOCK_HTTP_FILE=str(self.home / "http-sequence"),
            MOCK_PGREP_STATUS="1",
            MOCK_START_EXIT="0",
            MOCK_HC_EXIT="0",
            MOCK_HC_BODY="OK",
            MOCK_HC_STATUS="200",
        )
        self.mock("curl", """
# External requests must provide the URL via stdin rather than argv.
# Consume a separate mocked response; never contact the network.
if [ "$1" = "--disable" ]; then
    [[ "$2" = "--config" && "$3" = "-" ]] || exit 98
    for argument in "$@"; do
        if [[ "$argument" == *hc-ping.com* ]]; then
            touch "$HOME/credential-in-argv"
            exit 98
        fi
    done
    cat >> "$HOME/healthchecks.calls"
    printf '%s\\n%s' "$MOCK_HC_BODY" "$MOCK_HC_STATUS"
    exit "$MOCK_HC_EXIT"
fi
# Consume the next local HTTP probe response.
if ! IFS= read -r status < "$MOCK_HTTP_FILE"; then
    echo "Unexpected HTTP probe" >&2
    exit 99
fi
tail -n +2 "$MOCK_HTTP_FILE" > "$MOCK_HTTP_FILE.next"
mv "$MOCK_HTTP_FILE.next" "$MOCK_HTTP_FILE"
printf '%s' "$status"
[ "$status" != 000 ]
""")
        self.mock("pgrep", 'exit "$MOCK_PGREP_STATUS"')
        self.mock("sleep", "exit 0")
        self.mock("termux-wake-lock", 'touch "$HOME/wake.called"')
        self.mock("termux-wake-unlock", "exit 0")
        self.mock("logrotate", "exit 0")
        self.mock("proot-distro", 'touch "$HOME/unexpected-launch"; exit 99')

        start = self.home / ".termux/boot/start-music-server.sh"
        start.parent.mkdir(parents=True)
        start.write_text(
            '#!/bin/bash\nprintf "%s\\n" "$1" >> "$HOME/watchdog.calls"\n'
            'exit "$MOCK_START_EXIT"\n'
        )
        start.chmod(0o700)

    def tearDown(self):
        self.assertFalse((self.home / "unexpected-launch").exists())
        self.assertFalse((self.home / "credential-in-argv").exists())

    def mock(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def responses(self, *statuses):
        Path(self.env["MOCK_HTTP_FILE"]).write_text(
            "".join(f"{status}\n" for status in statuses)
        )

    def run_script(self, name, *args, expected=0):
        result = subprocess.run(
            ["bash", str(ROOT / "scripts" / f"{name}-music-server.sh"), *args],
            env=self.env, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def rows(self):
        with (self.state / "availability.csv").open(newline="") as stream:
            return list(csv.DictReader(stream))

    def healthchecks_config(self, content=None, mode=0o600):
        config = self.config.parent / "healthchecks.conf"
        if content is None:
            content = f"HEARTBEAT_URL={HEARTBEAT_URL}\nNAVIDROME_URL={NAVIDROME_URL}\n"
        config.write_text(content)
        config.chmod(mode)
        return config

    def healthchecks_calls(self):
        path = self.home / "healthchecks.calls"
        if not path.exists():
            return []
        return path.read_text().splitlines()

    def assert_healthchecks(self, *urls):
        self.assertEqual(self.healthchecks_calls(), [f'url = "{url}"' for url in urls])

    def monitor_log(self):
        return (self.home / "monitor.log").read_text()

    def test_syntax(self):
        for path in [*ROOT.glob("scripts/*.sh"), *ROOT.glob("lib/*.sh")]:
            with self.subTest(path=path):
                subprocess.run(["bash", "-n", str(path)], check=True)

    def test_missing_config(self):
        self.config.unlink()
        result = self.run_script("start", expected=1)
        self.assertIn("Missing or unreadable", result.stderr)
        self.assertFalse((self.home / "wake.called").exists())

    def test_invalid_port(self):
        with self.config.open("a") as stream:
            stream.write("SERVER_PORT=65536\n")
        result = self.run_script("start", expected=1)
        self.assertIn("SERVER_PORT", result.stderr)

    def test_placeholder_requires_configuration(self):
        self.config.write_text('SDCARD_ROOT="/storage/YOUR-SDCARD-ID"\n')
        result = self.run_script("start", expected=1)
        self.assertIn("Replace YOUR-SDCARD-ID", result.stderr)

    def test_resume_clears_maintenance(self):
        marker = self.state / "music-server.maintenance"
        marker.touch()
        self.responses("302")
        # A responding port must still prevent a duplicate launch.
        self.run_script("start", "--resume", expected=1)
        self.assertFalse(marker.exists())

    def test_launcher_identity(self):
        correct = (
            "/data/data/com.termux/files/usr/bin/proot --kill-on-exit "
            f"--bind={self.card}:/media/microsd /bin/bash -c "
            "/usr/local/bin/navidrome --configfile /etc/navidrome/navidrome.toml"
        )
        for command, expected in [
            (correct, 0),
            (correct.replace(":/media/microsd", ":/media/other"), 1),
            (correct.replace("navidrome.toml", "other.toml"), 1),
            ("unrelated process", 1),
        ]:
            with self.subTest(command=command):
                result = subprocess.run(
                    ["bash", "-c", 'source "$HOME/.local/lib/music-server/common.sh" && is_expected_launcher "$1"', "test", command],
                    env=self.env, timeout=10,
                )
                self.assertEqual(result.returncode, expected)

    def test_maintenance_blocks_boot_and_watchdog(self):
        (self.state / "music-server.maintenance").touch()
        for mode in ("--boot", "--watchdog"):
            self.run_script("start", mode, expected=75)
        self.assertFalse((self.home / "wake.called").exists())

    def test_stop_without_pid_enables_maintenance(self):
        self.run_script("stop")
        self.assertTrue((self.state / "music-server.maintenance").exists())

    def test_stop_refuses_invalid_pid(self):
        (self.home / "navidrome.pid").write_text("0\n")
        self.run_script("stop", expected=1)

    def test_existing_process_blocks_start(self):
        self.env["MOCK_PGREP_STATUS"] = "0"
        self.run_script("start", expected=1)
        self.assertIn("duplicate instance", (self.home / "navidrome-boot.log").read_text())

    def test_occupied_port_blocks_start(self):
        self.responses("302")
        self.run_script("start", expected=1)
        self.assertIn("HTTP service already responds", (self.home / "navidrome-boot.log").read_text())

    def test_watchdog_cooldown(self):
        (self.state / "music-server-last-recovery").write_text(str(int(time.time())))
        self.responses("000")
        self.run_script("start", "--watchdog", expected=75)

    def test_monitor_healthy_appends_csv(self):
        self.responses("302", "302")
        self.run_script("monitor")
        self.run_script("monitor")
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(
                [row[key] for key in ("maintenance_start", "maintenance_end",
                                      "http_initial", "http_final", "startup_exit_code")],
                ["0", "0", "302", "302", "none"],
            )
            times = [int(row[key]) for key in ("check_started", "first_probe", "last_probe", "check_finished")]
            self.assertEqual(times, sorted(times))
        self.assertFalse((self.home / "watchdog.calls").exists())

    def test_monitor_recovery(self):
        self.responses("000", "000", "302")
        self.run_script("monitor")
        row, = self.rows()
        self.assertEqual((row["http_initial"], row["http_final"], row["startup_exit_code"]),
                         ("000", "302", "0"))
        self.assertEqual((self.home / "watchdog.calls").read_text(), "--watchdog\n")

    def test_monitor_deferred_recovery(self):
        self.env["MOCK_START_EXIT"] = "75"
        self.responses("000", "000", "000")
        self.run_script("monitor")
        row, = self.rows()
        self.assertEqual((row["http_final"], row["startup_exit_code"]), ("000", "75"))

    def test_monitor_transient_failure(self):
        self.responses("000", "302")
        self.run_script("monitor")
        row, = self.rows()
        self.assertEqual((row["http_initial"], row["http_final"], row["startup_exit_code"]),
                         ("000", "302", "none"))
        self.assertFalse((self.home / "watchdog.calls").exists())

    def test_monitor_maintenance(self):
        (self.state / "music-server.maintenance").touch()
        self.responses("000")
        self.run_script("monitor")
        row, = self.rows()
        self.assertEqual((row["maintenance_start"], row["maintenance_end"], row["startup_exit_code"]),
                         ("1", "1", "none"))
        self.assertFalse((self.home / "watchdog.calls").exists())

    def test_healthchecks_disabled(self):
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertEqual(len(self.rows()), 1)
        self.assertNotIn("Healthchecks", self.monitor_log())

    def test_healthchecks_blank_configuration(self):
        self.healthchecks_config("# optional\nHEARTBEAT_URL=\nNAVIDROME_URL=\n")
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertEqual(len(self.rows()), 1)

    def test_healthchecks_healthy(self):
        self.healthchecks_config()
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertIn("monitor heartbeat signal accepted", self.monitor_log())
        self.assertIn("Navidrome policy (healthy) signal accepted", self.monitor_log())
        self.assertNotIn(HEARTBEAT_URL, self.monitor_log())
        self.assertNotIn(NAVIDROME_URL, self.monitor_log())

    def test_healthchecks_recovered(self):
        self.healthchecks_config()
        self.responses("000", "000", "302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertEqual(self.rows()[0]["startup_exit_code"], "0")

    def test_healthchecks_transient_failure(self):
        self.healthchecks_config()
        self.responses("000", "302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertEqual(self.rows()[0]["startup_exit_code"], "none")

    def test_healthchecks_unrecovered(self):
        self.healthchecks_config()
        self.responses("000", "000", "000")
        self.env["MOCK_START_EXIT"] = "75"
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL + "/fail")
        self.assertEqual(self.rows()[0]["http_final"], "000")

    def test_healthchecks_http_error(self):
        self.healthchecks_config()
        self.responses("503")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL + "/fail")
        self.assertFalse((self.home / "watchdog.calls").exists())

    def test_healthchecks_maintenance(self):
        self.healthchecks_config()
        (self.state / "music-server.maintenance").touch()
        self.responses("000")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertIn("Navidrome policy (maintenance) signal accepted", self.monitor_log())
        self.assertEqual(self.rows()[0]["maintenance_end"], "1")

    def test_healthchecks_one_check_enabled(self):
        self.healthchecks_config(f"HEARTBEAT_URL={HEARTBEAT_URL}\nNAVIDROME_URL=\n")
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL)

    def test_healthchecks_invalid_url(self):
        invalid = "https://hc-ping.com.invalid/not-a-real-check"
        self.healthchecks_config(f"HEARTBEAT_URL={invalid}\nNAVIDROME_URL={NAVIDROME_URL}\n")
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertNotIn(invalid, self.monitor_log())
        self.assertIn("reporting skipped", self.monitor_log())
        self.assertEqual(len(self.rows()), 1)

    def test_healthchecks_config_is_not_executed(self):
        self.healthchecks_config(f"touch {self.home}/executed\n")
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertFalse((self.home / "executed").exists())
        self.assertIn("reporting skipped", self.monitor_log())

    def test_healthchecks_duplicate_urls(self):
        self.healthchecks_config(f"HEARTBEAT_URL={HEARTBEAT_URL}\nNAVIDROME_URL={HEARTBEAT_URL}\n")
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertIn("reporting skipped", self.monitor_log())

    def test_healthchecks_duplicate_setting(self):
        self.healthchecks_config(
            f"HEARTBEAT_URL={HEARTBEAT_URL}\nHEARTBEAT_URL={NAVIDROME_URL}\n"
        )
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertIn("Duplicate Healthchecks heartbeat setting", self.monitor_log())

    def test_healthchecks_symlink_rejected(self):
        config = self.healthchecks_config()
        target = self.home / "other-config"
        config.rename(target)
        config.symlink_to(target)
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertIn("private regular file", self.monitor_log())

    def test_healthchecks_unsafe_permissions(self):
        self.healthchecks_config(mode=0o644)
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks()
        self.assertIn("private regular file", self.monitor_log())

    def test_healthchecks_network_failure(self):
        self.healthchecks_config()
        self.env["MOCK_HC_EXIT"] = "28"
        self.responses("000", "000", "302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertEqual(self.rows()[0]["startup_exit_code"], "0")
        self.assertEqual(self.rows()[0]["http_final"], "302")
        self.assertEqual(self.monitor_log().count("signal not confirmed"), 2)

    def test_healthchecks_ignored_ping(self):
        self.healthchecks_config()
        self.env["MOCK_HC_BODY"] = "OK (not found)"
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertNotIn("signal accepted", self.monitor_log())
        self.assertEqual(self.monitor_log().count("signal not confirmed"), 2)

    def test_healthchecks_unexpected_http_status(self):
        self.healthchecks_config()
        self.env["MOCK_HC_STATUS"] = "302"
        self.responses("302")
        self.run_script("monitor")
        self.assert_healthchecks(HEARTBEAT_URL, NAVIDROME_URL)
        self.assertEqual(self.monitor_log().count("signal not confirmed"), 2)

    def test_monitor_overlap_is_skipped(self):
        self.healthchecks_config()
        with (self.state / "music-server-monitor.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.run_script("monitor")
            self.assertFalse((self.state / "availability.csv").exists())
            self.assert_healthchecks()


if __name__ == "__main__":
    unittest.main()

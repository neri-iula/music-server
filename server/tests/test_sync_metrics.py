"""Offline regression tests using an isolated local Git repository, not GitHub."""
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync-metrics.sh"
HEADER = ("check_started,first_probe,last_probe,check_finished,maintenance_start,"
          "maintenance_end,http_initial,http_final,startup_exit_code\n")
ROW = "1000,1000,1000,1000,0,0,302,302,none\n"
ROW2 = "1900,1900,1900,1900,0,0,302,302,none\n"


class TestMetricsSync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.state = self.home / ".local/state"
        self.config = self.home / ".config/music-server"
        self.ssh = self.home / ".ssh"
        for directory in (self.state, self.config, self.ssh):
            directory.mkdir(parents=True)
        self.csv = self.state / "availability.csv"
        self.csv.write_text(HEADER + ROW)
        (self.config / "metrics-repository").write_text("test-owner/test-metrics\n")
        key = self.ssh / "music-server-metrics"
        key.touch(mode=0o600)
        self.remote = self.root / "remote.git"
        self.env = os.environ | {
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{self.remote.as_uri()}.insteadOf",
            "GIT_CONFIG_VALUE_0": "git@github.com:test-owner/test-metrics.git"
        }
        self.git("init", "--bare", "--initial-branch=main", str(self.remote))
        seed = self.root / "seed"
        self.git("init", "--initial-branch=main", str(seed))
        (seed / "README.md").write_text("Private test repository\n")
        self.git("-C", str(seed), "add", "README.md")
        self.git("-C", str(seed), "-c", "user.name=Test", "-c",
                 "user.email=test@localhost", "commit", "-m", "Seed repository")
        self.git("-C", str(seed), "push", str(self.remote), "main")

    def git(self, *args):
        return subprocess.run(["git", *args], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def sync(self, expected=0):
        result = subprocess.run(["bash", str(SCRIPT)], env=self.env,
                                capture_output=True, text=True, timeout=30)
        log = (self.state / "music-server-metrics-sync.last.log")
        output = log.read_text() if log.exists() else result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def remote_csv(self):
        return self.git("--git-dir", str(self.remote), "show", "main:availability.csv") + "\n"

    def count(self):
        return self.git("--git-dir", str(self.remote), "rev-list", "--count", "main")

    def test_initial_upload_and_idempotency(self):
        self.assertIn("uploaded successfully", self.sync())
        self.assertEqual(self.remote_csv(), HEADER + ROW)
        count = self.count()
        self.assertIn("already current", self.sync())
        self.assertEqual(self.count(), count)

    def test_append_upload_after_remote_report_commit(self):
        self.sync()
        other = self.root / "reporter"
        self.git("clone", str(self.remote), str(other))
        (other / "report.txt").write_text("Report\n")
        self.git("-C", str(other), "add", "report.txt")
        self.git("-C", str(other), "-c", "user.name=Test", "-c",
                 "user.email=test@localhost", "commit", "-m", "Report commit")
        self.git("-C", str(other), "push", "origin", "main")
        self.csv.write_text(HEADER + ROW + ROW2)
        self.sync()
        self.assertEqual(self.remote_csv(), HEADER + ROW + ROW2)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show",
                                  "main:report.txt"), "Report")

    def test_reject_shorter_source(self):
        self.csv.write_text(HEADER + ROW + ROW2)
        self.sync()
        self.csv.write_text(HEADER + ROW)
        self.assertIn("not an append-only continuation", self.sync(1))
        self.assertEqual(self.remote_csv(), HEADER + ROW + ROW2)

    def test_reject_divergent_source(self):
        self.sync()
        self.csv.write_text(HEADER + ROW2 + ROW)
        self.assertIn("not an append-only continuation", self.sync(1))
        self.assertEqual(self.remote_csv(), HEADER + ROW)

    def test_invalid_header(self):
        self.csv.write_text("invalid\n" + ROW)
        self.assertIn("Unexpected CSV header", self.sync(1))
        self.assertEqual(self.count(), "1")

    def test_incomplete_measurement(self):
        self.csv.write_text(HEADER + ROW + ROW2.rstrip("\n"))
        self.assertIn("does not end in a newline", self.sync(1))
        self.assertEqual(self.count(), "1")

    def test_missing_source(self):
        self.csv.unlink()
        self.assertIn("Could not snapshot", self.sync(1))
        self.assertEqual(self.count(), "1")

    def test_reject_existing_project_target(self):
        (self.config / "metrics-repository").write_text("owner/music-server\n")
        self.assertIn("separate private", self.sync(1))

    def test_reject_unsafe_key_mode(self):
        (self.ssh / "music-server-metrics").chmod(0o644)
        self.assertIn("mode 600 or 400", self.sync(1))

    def test_overlapping_sync_is_deferred(self):
        with (self.state / "music-server-metrics-sync.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.sync(75)
        self.assertEqual(self.count(), "1")

    def test_failed_push_preserves_source_and_next_attempt_can_succeed(self):
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        self.sync(1)
        self.assertEqual(self.csv.read_text(), HEADER + ROW)
        self.assertEqual(self.count(), "1")
        self.assertFalse(list(self.state.glob("metrics-sync.*")))
        hook.unlink()
        self.sync()
        self.assertEqual(self.remote_csv(), HEADER + ROW)


if __name__ == "__main__":
    unittest.main()

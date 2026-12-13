"""Verify that the offline demo renders without any input files."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/hyperboiled-ssh-pq-audit/scripts/report.py"


class DemoTest(unittest.TestCase):
    def run_demo(self, directory, *flags):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--demo", "--html", "demo.html", *flags],
            cwd=directory, capture_output=True, text=True, check=False,
        )

    def test_synthetic_fixture_uses_report_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_demo(directory)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = (Path(directory) / "demo.html").read_text(encoding="utf-8")
            for output in (result.stdout, page):
                self.assertIn("Demo report · Synthetic data", output)
                self.assertIn("edge-gateway-01", output)
                self.assertIn("alice@198.51.100.46:22", output)
                self.assertIn("ingest-worker-07", output)
                self.assertIn("alice@203.0.113.74:22", output)
                self.assertIn("1 verified session", output)
                self.assertIn("1 passed · 2 review · 5 unknown", output)
                self.assertIn("mlkem768x25519-sha256", output)
                self.assertIn("ssh-ed25519 (classical)", output)
                self.assertIn("No observation", output)
                self.assertIn("OpenSSH warning concerns key exchange", output)

    def test_summary_keeps_host_details_in_the_local_file(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_demo(directory, "--summary-only")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = Path(directory) / "demo.html"
            self.assertIn("edge-gateway-01", report.read_text())
            self.assertNotIn("edge-gateway-01", result.stdout)
            self.assertNotIn("alice@", result.stdout)
            self.assertIn("1 verified session", result.stdout)
            self.assertEqual(report.stat().st_mode & 0o077, 0)

    def test_demo_rejects_operator_inputs(self):
        options = (
            ("--inventory", "unread.json"), ("--evidence", "unread.json"),
            ("--account", "alice"), ("--unresolved-count", "0"), ("--partial-inventory",),
        )
        with tempfile.TemporaryDirectory() as directory:
            for flags in options:
                with self.subTest(flags=flags):
                    result = self.run_demo(directory, *flags)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertIn("--demo", result.stderr)
                    self.assertIn(flags[0], result.stderr)
                    self.assertFalse((Path(directory) / "demo.html").exists())

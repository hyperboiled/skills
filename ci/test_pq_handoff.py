"""Exercise the access-review CLI with synthetic, offline evidence."""

import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/hyperboiled-ssh-access-review/scripts/review.py"
HOSTS = ("edge.example", "worker.example", "absent.example")
SECRET = "ignored-password-and-notes-DO-NOT-PUBLISH"


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "inventory.txt").write_text("\n".join(HOSTS) + "\n", encoding="utf-8")
        (self.root / "recap.txt").write_text(
            "PLAY [deploy] *******************************************************************\n"
            f"ignored raw log {SECRET}\n"
            "PLAY RECAP *********************************************************************\n"
            "edge.example : ok=2 changed=1 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0\n"
            "worker.example : ok=0 changed=0 unreachable=1 failed=0 skipped=0 rescued=0 ignored=0\n",
            encoding="utf-8",
        )

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.root,
                              capture_output=True, text=True, check=False)

    def write_csv(self, headers, rows):
        path = self.root / "records.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(rows)
        return path

    def assert_private_stdout(self, result):
        for value in (*HOSTS, SECRET):
            self.assertNotIn(value, result.stdout)

    def test_recap_renders_scope_and_omits_raw_log(self):
        result = self.run_cli("--inventory", "inventory.txt", "--recap", "recap.txt", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.root / "new.html").read_text(encoding="utf-8")
        for host in HOSTS:
            self.assertIn(host, page)
        self.assertIn("unreachable", page.lower())
        self.assertIn("missing", page.lower())
        self.assertNotIn(SECRET, page)
        self.assert_private_stdout(result)

    def test_rotation_records_reopen_present_and_keep_missing_denial_pending(self):
        self.write_csv(["Host", "Linux account", "New key works", "Old fingerprint after deploy",
                        "Old key rejected", "Decision", "Owner", "Notes"], [
            [HOSTS[0], "ops", "Yes", "Present", "Yes", "Closed", "Alice", SECRET],
            [HOSTS[1], "ops", "Yes", "Absent", "", "Closed", "Bob", SECRET],
        ])
        result = self.run_cli("--inventory", "inventory.txt", "--records", "records.csv", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.root / "new.html").read_text(encoding="utf-8")
        self.assertIn("reopen", page.lower())
        self.assertIn("pending", page.lower())
        self.assertNotIn(SECRET, page)
        self.assert_private_stdout(result)

    def test_offboarding_empty_owner_is_unknown(self):
        self.write_csv(["Key owner", "Host", "Linux account", "Public-key fingerprint (SHA256)",
                        "Removal status", "Evidence or reference", "Verified at (UTC)",
                        "Follow-up owner", "Next check"], [
            ["", HOSTS[0], "ops", "SHA256:synthetic", "Pending", "", "", "", ""],
        ])
        result = self.run_cli("--inventory", "inventory.txt", "--records", "records.csv", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.root / "new.html").read_text(encoding="utf-8")
        self.assertIn("unknown owner", page.lower())
        self.assert_private_stdout(result)

    def test_demo_and_invalid_arguments(self):
        result = self.run_cli("--demo", "--html", "demo.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "demo.html").is_file())
        for args in (("--html", "out.html"),
                     ("--inventory", "inventory.txt", "--html", "out.html"),
                     ("--recap", "recap.txt", "--html", "out.html"),
                     ("--demo", "--inventory", "inventory.txt", "--html", "out.html"),
                     ("--demo", "--recap", "recap.txt", "--html", "out.html"),
                     ("--demo", "--records", "records.csv", "--html", "out.html"),
                     ("--inventory", "missing.txt", "--recap", "recap.txt", "--html", "out.html")):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / "out.html").exists())

    def test_realistic_runner_and_inventory_arrays_exclude_unrelated_work(self):
        (self.root / "inventory.json").write_text(
            '{"_meta":{"hostvars":{"edge":{"ansible_password":"redacted-fixture"}}},'
            '"staging":{"hosts":["edge","worker","backup"]}}')
        (self.root / "run.json").write_text(
            '{"event":"playbook_on_stats","event_data":{"ok":{"edge":1,"extra":2},'
            '"dark":{"worker":1},"processed":{"edge":1,"worker":1,"extra":1}}}')
        result = self.run_cli("--inventory", "inventory.json", "--recap", "run.json", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / "new.html"
        page = path.read_text()
        self.assertNotIn("redacted-fixture", page + result.stdout)
        self.assertNotIn(">extra<", page)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertIn("Run gaps 2", result.stdout)
        self.assertIn("Missing from run 1", result.stdout)
        self.assertIn("Outside scope 1", result.stdout)
        self.assertNotIn("Reopen", result.stdout)
        self.assertNotIn("<script", page)

    def test_recap_gap_blocks_positive_record_and_bad_outcome_wins(self):
        self.write_csv(["Host", "Linux account", "New key works", "Old fingerprint after deploy",
                        "Old key rejected", "Decision"], [
            [HOSTS[0], "alice", "Yes", "Absent", "Yes", "Closed"],
            [HOSTS[0], "bob", "Yes", "Present", "Yes", "Closed"],
            [HOSTS[1], "alice", "Yes", "Absent", "Yes", "Closed"],
        ])
        result = self.run_cli("--inventory", "inventory.txt", "--recap", "recap.txt",
                              "--records", "records.csv", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Reopen 1", result.stdout)
        self.assertIn("Pending 2", result.stdout)
        self.assertIn("Run gaps 2", result.stdout)

    def test_missing_reference_or_unusable_timestamp_is_pending(self):
        self.write_csv(["Key owner", "Host", "Linux account", "Public-key fingerprint (SHA256)",
                        "Removal status", "Verified at (UTC)", "Evidence or reference"], [
            ["Alice", host, "alice", "SHA256:" + "A" * 43, "Removal confirmed", stamp, ref]
            for host, stamp, ref in zip(HOSTS, ("2025-01-01T10:00Z", "junk", "2025-01-02T10:00Z"),
                                        (SECRET, SECRET, ""))
        ])
        result = self.run_cli("--inventory", "inventory.txt", "--records", "records.csv", "--html", "new.html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Pending 2", result.stdout)
        page = (self.root / "new.html").read_text()
        self.assertNotIn(SECRET, page)
        self.assertNotIn("SHA256:", page)

    def test_existing_output_is_not_overwritten(self):
        output = self.root / "existing.html"
        output.write_text("keep this", encoding="utf-8")
        result = self.run_cli("--inventory", "inventory.txt", "--recap", "recap.txt", "--html", "existing.html")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output.read_text(encoding="utf-8"), "keep this")


if __name__ == "__main__":
    unittest.main()

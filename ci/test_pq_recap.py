"""Verify offline coverage parsing with synthetic artifacts."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/hyperboiled-ssh-access-review/scripts/ansible_recap.py"
SPEC = importlib.util.spec_from_file_location("access_review_coverage", SCRIPT)
COVERAGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COVERAGE)
HEADER = "PLAY RECAP *********************************************************"
ZERO = "ok=0 changed=0 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0"


class CoverageTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, text, name="artifact.txt"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_scope_accepts_three_formats_and_ignores_variables(self):
        expected = ["edge-gateway-01", "ingest-worker-07"]
        for raw in (
            "\n".join(expected),
            json.dumps([{"id": name, "host": "192.0.2.1"} for name in expected]),
            json.dumps({
                "_meta": {"hostvars": {expected[0]: {"ansible_host": "192.0.2.1"}}},
                "all": {"hosts": expected},
                "lab": {"hosts": expected[:1], "vars": {"ansible_host": "192.0.2.2"}},
            }),
        ):
            self.assertEqual(COVERAGE.read_scope(self.write(raw)), expected)

    def test_text_recap_preserves_unknown_and_failure_states(self):
        rows = {
            "edge": ({"ok": 1, "changed": 1}, "Reported"),
            "worker": ({"ok": 1, "unreachable": 1, "ignored": 1}, "Unreachable"),
            "relay": ({"ok": 1, "failed": 1, "rescued": 1}, "Failed"),
            "archive": ({"ok": 1, "ignored": 1}, "Review"),
            "database": ({"ok": 1, "rescued": 1}, "Review"),
            "proxy": ({"skipped": 1}, "Skipped"),
            "queue": ({}, "No result"),
        }
        rendered = [HEADER]
        for name, (counts, _) in rows.items():
            fields = " ".join(
                f"{key}={counts.get(key, 0)}" for key in
                ("ok", "changed", "unreachable", "failed", "skipped", "rescued", "ignored")
            )
            rendered.append(f"\x1b[32m{name}\x1b[0m  : {fields}")
        raw = "\n".join(["PLAY [fixture] *****", *rendered, ""])
        self.assertEqual(COVERAGE.read_recap(self.write(raw)),
                         {name: expected for name, (_, expected) in rows.items()})

    def test_runner_event_reads_known_counters_and_processed_hosts(self):
        path = self.write(json.dumps({
            "event": "playbook_on_stats", "stdout": HEADER,
            "event_data": {
                "processed": {"edge": 1, "relay": 1, "worker": 1},
                "ok": {"edge": 2, "worker": 1},
                "dark": {"worker": 1},
                "other": {"proxy": 2},
            },
        }), "stats.json")
        self.assertEqual(COVERAGE.read_recap(path), {
            "edge": "Reported", "relay": "No result", "worker": "Unreachable",
        })

    def test_rejects_ambiguous_malformed_or_oversized_artifacts(self):
        row = f"edge : {ZERO}"
        good = f"{HEADER}\n{row}\n"
        event = '{"event":"playbook_on_stats","event_data":{"ok":{"edge":1}}}'
        for raw in (
            good + good, good + row, good + "PLAY [unfinished] *****",
            f"{HEADER}\nedge : ok=1", good.replace("ok=0", "ok=1 ok=2"),
            event + event, event.replace('"edge":1', '"edge":1,"edge":2'),
            event.replace('"edge":1', '"private-fixture":true'),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError) as error:
                    COVERAGE.read_recap(self.write(raw))
                self.assertNotIn("private-fixture", str(error.exception))
        for raw in ("edge\nedge", '[{"id":"edge"},{"id":"edge"}]', "-edge", "[]"):
            with self.assertRaises(ValueError):
                COVERAGE.read_scope(self.write(raw))
        with self.assertRaisesRegex(ValueError, "size limit"):
            COVERAGE.read_scope(self.write("x" * (COVERAGE.MAX_BYTES + 1)))

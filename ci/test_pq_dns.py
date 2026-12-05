"""Verify that an absolute DNS name stays distinct from a search-relative name."""

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/hyperboiled-ssh-pq-audit/scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import inventory
import observe
import report


class DNSBindingTest(unittest.TestCase):
    def test_static_inventory_preserves_root_dot(self):
        source = "[fleet]\nselected ansible_host=DB. ansible_user=ops\n"
        row, = inventory.parse_ini(source).rows("fleet", None, None)
        self.assertEqual(row["host"], "db.")

    def test_report_rejects_relative_evidence_for_absolute_target(self):
        target = dict(id="selected", host="db.", port=22, account="ops")
        observed = dict(target, host="db", observed_at="2025-01-01T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "unmatched observation"):
            report.assess([target], [observed])

    def test_trace_binds_the_literal_dns_name(self):
        marker = b"debug1: Authenticating to DB.:22 as 'ops'\n"
        with self.assertRaisesRegex(observe.EvidenceError, "Observed host conflicts"):
            observe.trace_session(marker, "db", 22, "ops", True)
        self.assertEqual(observe.trace_session(marker, "db.", 22, "ops", True), {})

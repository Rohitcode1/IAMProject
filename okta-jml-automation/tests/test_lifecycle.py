"""End-to-end tests for the joiner, mover and leaver flows.

Run with:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from okta_jml.audit import AuditLog          # noqa: E402
from okta_jml.client import OktaClient       # noqa: E402
from okta_jml.lifecycle import Change, LifecycleRunner, read_changes  # noqa: E402
from tests.fake_okta import FakeOkta         # noqa: E402


class LifecycleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeOkta()
        for name in ("Okta-Everyone", "Finance-Users", "Engineering-Users",
                     "IAM-Operators", "Sales-Users", "PowerBI-Viewers"):
            self.fake.add_group(name)
        self.tmp = tempfile.mkdtemp()
        self.audit_path = os.path.join(self.tmp, "audit.jsonl")
        self.client = OktaClient("https://example.okta.com", "token",
                                 transport=self.fake)
        self.audit = AuditLog(self.audit_path)
        self.runner = LifecycleRunner(self.client, self.audit)

    # -------------------------------------------------------------- joiner
    def test_joiner_creates_activates_and_grants_groups(self) -> None:
        change = Change.from_row({
            "action": "joiner", "email": "priya.nair@example.com",
            "first_name": "Priya", "last_name": "Nair", "department": "Finance",
            "title": "Financial Analyst",
            "groups": "Finance-Users;Okta-Everyone",
        })
        result = self.runner.apply(change)

        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.fake.users["priya.nair@example.com"]["status"], "ACTIVE")
        self.assertEqual(self.fake.groups_of("priya.nair@example.com"),
                         ["Finance-Users", "Okta-Everyone"])

        events = [e["event"] for e in self.audit.entries]
        self.assertIn("user_created", events)
        self.assertIn("user_activated", events)
        self.assertEqual(events.count("group_added"), 2)

    def test_joiner_is_idempotent(self) -> None:
        change = Change.from_row({"action": "joiner", "email": "a@example.com",
                                  "groups": "Okta-Everyone"})
        self.runner.apply(change)
        second = self.runner.apply(change)
        self.assertEqual(second["status"], "skipped")
        self.assertEqual(self.fake.mutations.count("create:a@example.com"), 1)

    def test_joiner_reports_missing_group_and_still_creates_user(self) -> None:
        change = Change.from_row({"action": "joiner", "email": "b@example.com",
                                  "groups": "Okta-Everyone;Not-A-Real-Group"})
        result = self.runner.apply(change)
        self.assertEqual(result["status"], "applied")
        events = [e["event"] for e in self.audit.entries]
        self.assertIn("group_missing", events)
        self.assertEqual(self.fake.groups_of("b@example.com"), ["Okta-Everyone"])

    # --------------------------------------------------------------- mover
    def test_mover_adds_new_groups_and_removes_old_ones(self) -> None:
        self.fake.add_user("neha.gupta@example.com", ["Finance-Users", "Okta-Everyone"])
        change = Change.from_row({
            "action": "mover", "email": "neha.gupta@example.com",
            "department": "Identity and Access Management",
            "title": "IAM Engineer",
            "groups": "Engineering-Users;IAM-Operators;Okta-Everyone",
        })
        result = self.runner.apply(change)

        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.fake.groups_of("neha.gupta@example.com"),
                         ["Engineering-Users", "IAM-Operators", "Okta-Everyone"])
        self.assertIn("Finance-Users", result["groups_removed"])
        self.assertIn("IAM-Operators", result["groups_added"])
        self.assertEqual(self.fake.users["neha.gupta@example.com"]["profile"]["title"],
                         "IAM Engineer")

    def test_mover_skips_unknown_user(self) -> None:
        change = Change.from_row({"action": "mover", "email": "ghost@example.com",
                                  "groups": "Okta-Everyone"})
        self.assertEqual(self.runner.apply(change)["status"], "skipped")

    # -------------------------------------------------------------- leaver
    def test_leaver_ends_sessions_removes_access_then_deactivates(self) -> None:
        user_id = self.fake.add_user("sunita.rao@example.com",
                                     ["Okta-Everyone", "Sales-Users"])
        change = Change.from_row({"action": "leaver",
                                  "email": "sunita.rao@example.com"})
        result = self.runner.apply(change)

        self.assertEqual(result["status"], "applied")
        self.assertIn(user_id, self.fake.sessions_ended)
        self.assertEqual(self.fake.groups_of("sunita.rao@example.com"), [])
        self.assertEqual(self.fake.users["sunita.rao@example.com"]["status"],
                         "DEPROVISIONED")

        order = [e["event"] for e in self.audit.entries]
        self.assertLess(order.index("sessions_ended"), order.index("user_deactivated"))

    # ------------------------------------------------------------- dry run
    def test_dry_run_touches_nothing(self) -> None:
        dry = OktaClient("https://example.okta.com", "token", transport=self.fake,
                         dry_run=True)
        audit = AuditLog(os.path.join(self.tmp, "dry.jsonl"), dry_run=True)
        runner = LifecycleRunner(dry, audit)
        runner.apply(Change.from_row({"action": "joiner", "email": "dry@example.com",
                                      "groups": "Okta-Everyone"}))
        self.assertEqual(self.fake.mutations, [])
        self.assertNotIn("dry@example.com", self.fake.users)
        self.assertTrue(dry.calls)
        self.assertEqual(audit.entries[0]["mode"], "dry_run")

    def test_offline_dry_run_plans_every_change(self) -> None:
        """With no token there is no tenant to read, so every row is planned."""
        offline = OktaClient("https://example.okta.com", "", dry_run=True)
        audit = AuditLog(os.path.join(self.tmp, "offline.jsonl"), dry_run=True)
        runner = LifecycleRunner(offline, audit)
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "sample_lifecycle.csv")
        results = [runner.apply(change) for change in read_changes(path)]
        self.assertEqual([r["status"] for r in results], ["applied"] * 6)

    # ------------------------------------------------------------ csv input
    def test_sample_file_parses(self) -> None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "sample_lifecycle.csv")
        changes = read_changes(path)
        self.assertEqual(len(changes), 6)
        self.assertEqual({c.action for c in changes}, {"joiner", "mover", "leaver"})
        self.assertEqual(changes[0].groups[0], "Finance-Users")

    def test_audit_log_is_json_lines(self) -> None:
        self.runner.apply(Change.from_row({"action": "joiner", "email": "c@example.com"}))
        with open(self.audit_path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        self.assertTrue(all("ts" in line and "event" in line for line in lines))
        self.assertEqual(lines[0]["mode"], "applied")


if __name__ == "__main__":
    unittest.main()

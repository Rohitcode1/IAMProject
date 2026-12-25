"""Tests for the JIT access flow: request shaping, guardrails, session audit.

    python3 -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import boto3                                                        # noqa: E402
from botocore.stub import Stubber                                   # noqa: E402

import request_access                                               # noqa: E402
from audit_sessions import summarise_events                         # noqa: E402
from check_guardrails import evaluate                               # noqa: E402

ROLE = "arn:aws:iam::111122223333:role/JIT-Privileged-Access"
FIXTURES = os.path.join(ROOT, "tests", "fixtures")


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return json.load(handle)


class RequestAccessTest(unittest.TestCase):
    def test_request_carries_reason_and_ticket_tags(self) -> None:
        request = request_access.build_request(ROLE, "rohit-incident", "INC0012345 reset sync",
                                              "INC0012345", 3600, None, None)
        self.assertEqual(request["DurationSeconds"], 3600)
        self.assertEqual({tag["Key"]: tag["Value"] for tag in request["Tags"]},
                         {"justification": "INC0012345 reset sync", "ticket": "INC0012345"})
        self.assertNotIn("SerialNumber", request)

    def test_mfa_is_passed_through_when_given(self) -> None:
        request = request_access.build_request(ROLE, "s", "why", "T1", 900,
                                              "arn:aws:iam::1:mfa/rohit", "123456")
        self.assertEqual(request["SerialNumber"], "arn:aws:iam::1:mfa/rohit")
        self.assertEqual(request["TokenCode"], "123456")

    def test_duration_above_one_hour_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            request_access.build_request(ROLE, "s", "why", "T1", 43200, None, None)

    def test_duration_below_fifteen_minutes_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            request_access.build_request(ROLE, "s", "why", "T1", 60, None, None)

    def test_reason_and_ticket_are_required(self) -> None:
        with self.assertRaises(ValueError):
            request_access.build_request(ROLE, "s", "   ", "T1", 900, None, None)
        with self.assertRaises(ValueError):
            request_access.build_request(ROLE, "s", "why", "", 900, None, None)

    def test_a_user_arn_is_not_a_role(self) -> None:
        with self.assertRaises(ValueError):
            request_access.build_request("arn:aws:iam::111122223333:user/rohit", "s",
                                         "why", "T1", 900, None, None)

    def test_session_record_never_holds_credentials(self) -> None:
        response = {"Credentials": {"AccessKeyId": "ASIA", "SecretAccessKey": "secret",
                                    "SessionToken": "token",
                                    "Expiration": datetime(2026, 12, 25, 5, 0,
                                                           tzinfo=timezone.utc)},
                    "AssumedRoleUser": {"Arn": "arn:aws:sts::1:assumed-role/JIT/x",
                                        "AssumedRoleId": "AROA:x"}}
        record = request_access.session_record(response, "why", "T1")
        serialised = json.dumps(record)
        self.assertNotIn("secret", serialised)
        self.assertNotIn("ASIA", serialised)
        self.assertIn("2026-12-25T05:00:00", serialised)

    def test_main_calls_sts_with_the_shaped_request(self) -> None:
        sts = boto3.client("sts", region_name="us-east-1",
                           aws_access_key_id="x", aws_secret_access_key="y")
        stubber = Stubber(sts)
        expected = {"RoleArn": ROLE, "RoleSessionName": "jit-session", "DurationSeconds": 900,
                    "Tags": [{"Key": "justification", "Value": "why"},
                             {"Key": "ticket", "Value": "T1"}]}
        stubber.add_response("assume_role", {
            "Credentials": {"AccessKeyId": "ASIAEXAMPLEKEY123456",
                            "SecretAccessKey": "example-secret-key",
                            "SessionToken": "example-session-token",
                            "Expiration": datetime(2026, 12, 25, 5, 0, tzinfo=timezone.utc)},
            "AssumedRoleUser": {"Arn": "arn:aws:sts::1:assumed-role/JIT/x",
                                "AssumedRoleId": "AROA:x"},
        }, expected)
        stubber.activate()

        tmp = tempfile.mkdtemp()
        log = os.path.join(tmp, "sessions.jsonl")
        with mock.patch("boto3.client", return_value=sts):
            code = request_access.main(["--role", ROLE, "--reason", "why", "--ticket", "T1",
                                        "--duration", "900", "--log", log])
        stubber.assert_no_pending_responses()
        self.assertEqual(code, 0)
        with open(log, encoding="utf-8") as handle:
            record = json.loads(handle.readline())
        self.assertEqual(record["ticket"], "T1")
        self.assertTrue(record["expires_at"].startswith("2026-12-25T05:00"))


class GuardrailTest(unittest.TestCase):
    def test_compliant_role_passes(self) -> None:
        self.assertEqual(evaluate(load("role-ok.json")), [])

    def test_permissive_role_reports_every_problem(self) -> None:
        problems = " ".join(evaluate(load("role-bad.json")))
        self.assertIn("MaxSessionDuration", problems)
        self.assertIn("any principal", problems)
        self.assertIn("MFA", problems)
        self.assertIn("justification", problems)

    def test_cli_exits_non_zero_on_a_bad_snapshot(self) -> None:
        import check_guardrails
        self.assertEqual(check_guardrails.main(
            ["--from-file", os.path.join(FIXTURES, "role-bad.json")]), 1)
        self.assertEqual(check_guardrails.main(
            ["--from-file", os.path.join(FIXTURES, "role-ok.json")]), 0)


class SessionAuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 25, 3, 30, tzinfo=timezone.utc)
        self.sessions = summarise_events(load("cloudtrail.json")["Events"],
                                         now=self.now, role_name="JIT-Privileged-Access")

    def test_only_the_jit_role_is_reported(self) -> None:
        self.assertEqual(len(self.sessions), 3)
        self.assertTrue(all("JIT-Privileged-Access" in s["role"] for s in self.sessions))

    def test_expiry_is_start_plus_duration(self) -> None:
        newest = self.sessions[0]
        started = datetime.fromisoformat(newest["started_at"])
        expires = datetime.fromisoformat(newest["expires_at"])
        self.assertEqual((expires - started).total_seconds(), newest["duration_seconds"])

    def test_live_and_expired_sessions_are_separated(self) -> None:
        active = [s for s in self.sessions if s["still_active"]]
        expired = [s for s in self.sessions if not s["still_active"]]
        # rohit-incident (03:00 + 60m) and the contractor's 12 hour session are
        # still live at 03:30; priya-migration (22:00 + 15m) has expired.
        self.assertEqual(len(active), 2)
        self.assertEqual(len(expired), 1)

    def test_mfa_and_tags_are_read_from_the_event(self) -> None:
        by_name = {s["session_name"]: s for s in self.sessions}
        self.assertTrue(by_name["rohit-incident"]["mfa_used"])
        self.assertEqual(by_name["rohit-incident"]["ticket"], "INC0012345")
        self.assertFalse(by_name["contractor"]["mfa_used"])
        self.assertEqual(by_name["contractor"]["justification"], "")
        self.assertEqual(by_name["contractor"]["duration_seconds"], 43200)

    def test_newer_sessions_come_first(self) -> None:
        starts = [s["started_at"] for s in self.sessions]
        self.assertEqual(starts, sorted(starts, reverse=True))


if __name__ == "__main__":
    unittest.main()

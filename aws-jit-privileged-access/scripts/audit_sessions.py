"""Report every JIT session, when it started, when it expires, and why.

Reads AssumeRole events from CloudTrail, pairs each with its session duration,
and shows which elevated sessions are still live right now. This is the report
that answers "who has admin at this moment, and who approved it".

    python3 scripts/audit_sessions.py --role JIT-Privileged-Access --hours 24
    python3 scripts/audit_sessions.py --from-file tests/fixtures/cloudtrail.json
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional


def _parse_time(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _tags(event: Dict[str, Any]) -> Dict[str, str]:
    parameters = event.get("requestParameters") or {}
    raw = parameters.get("tags") or []
    tags = {}
    if isinstance(raw, list):
        for tag in raw:
            if isinstance(tag, dict):
                key = tag.get("key") or tag.get("Key")
                value = tag.get("value") or tag.get("Value")
                if key:
                    tags[key] = value
    return tags


def _mfa_used(event: Dict[str, Any]) -> bool:
    additional = event.get("additionalEventData") or {}
    if str(additional.get("MFAUsed", "")).lower() in ("yes", "true"):
        return True
    identity = event.get("userIdentity") or {}
    attributes = (identity.get("sessionContext") or {}).get("attributes") or {}
    return str(attributes.get("mfaAuthenticated", "")).lower() == "true"


def summarise_events(events: List[Dict[str, Any]], now: Optional[datetime] = None,
                     role_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """Turn CloudTrail AssumeRole records into session rows. Pure, so it is testable."""
    now = now or datetime.now(timezone.utc)
    sessions: List[Dict[str, Any]] = []

    for record in events:
        event = record.get("CloudTrailEvent")
        if isinstance(event, str):
            try:
                event = json.loads(event)
            except json.JSONDecodeError:
                continue
        if not isinstance(event, dict):
            continue

        parameters = event.get("requestParameters") or {}
        role_arn = parameters.get("roleArn", "")
        if role_name and role_name not in role_arn:
            continue

        started = _parse_time(event.get("eventTime") or record.get("EventTime"))
        if started is None:
            continue
        try:
            duration = int(parameters.get("durationSeconds", 3600))
        except (TypeError, ValueError):
            duration = 3600
        expires = started + timedelta(seconds=duration)
        tags = _tags(event)
        identity = event.get("userIdentity") or {}

        sessions.append({
            "role": role_arn,
            "session_name": parameters.get("roleSessionName", ""),
            "requested_by": identity.get("arn") or identity.get("userName", ""),
            "source_ip": event.get("sourceIPAddress", ""),
            "started_at": started.isoformat(timespec="seconds"),
            "duration_seconds": duration,
            "expires_at": expires.isoformat(timespec="seconds"),
            "still_active": expires > now,
            "mfa_used": _mfa_used(event),
            "justification": tags.get("justification", ""),
            "ticket": tags.get("ticket", ""),
        })

    sessions.sort(key=lambda session: session["started_at"], reverse=True)
    return sessions


def fetch_events(hours: int, max_results: int = 50) -> List[Dict[str, Any]]:
    import boto3

    client = boto3.client("cloudtrail")
    paginator = client.get_paginator("lookup_events")
    events: List[Dict[str, Any]] = []
    for page in paginator.paginate(
        LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "AssumeRole"}],
        StartTime=datetime.now(timezone.utc) - timedelta(hours=hours),
        MaxResults=max_results,
    ):
        events.extend(page.get("Events", []))
    return events


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", help="role name or ARN to filter on")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--from-file", help="CloudTrail JSON response, for offline runs")
    parser.add_argument("--out", default="logs/jit-audit.json")
    args = parser.parse_args(argv)

    if args.from_file:
        with open(args.from_file, encoding="utf-8") as handle:
            payload = json.load(handle)
        events = payload.get("Events", payload)
    else:
        events = fetch_events(args.hours)

    sessions = summarise_events(events, role_name=args.role)
    active = [session for session in sessions if session["still_active"]]
    without_mfa = [session for session in sessions if not session["mfa_used"]]
    missing_reason = [session for session in sessions if not session["justification"]]

    header = f"{'started':<20} {'mins':>4} {'mfa':<4} {'active':<6} {'ticket':<12} {'session':<22} justification"
    print(header)
    print("-" * len(header))
    for session in sessions:
        print(f"{session['started_at'][:19]:<20} {session['duration_seconds'] // 60:>4} "
              f"{'yes' if session['mfa_used'] else 'NO':<4} "
              f"{'yes' if session['still_active'] else 'no':<6} "
              f"{session['ticket'][:12]:<12} {session['session_name'][:22]:<22} "
              f"{session['justification'][:60]}")

    print()
    print(f"{len(sessions)} session(s) in the window, {len(active)} still active")
    if without_mfa:
        print(f"WARNING: {len(without_mfa)} session(s) were assumed without MFA")
    if missing_reason:
        print(f"WARNING: {len(missing_reason)} session(s) carry no justification tag")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "sessions": sessions}, handle, indent=2)
    print(f"report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Request just-in-time privileged access.

    python3 scripts/request_access.py \
        --role arn:aws:iam::111122223333:role/JIT-Privileged-Access \
        --reason "INC0012345: reset a stuck IAM sync" \
        --ticket INC0012345 \
        --mfa-serial arn:aws:iam::111122223333:mfa/rohit \
        --mfa-code 123456

The role is only reachable with MFA, for at most an hour, and every session is
tagged with a reason and a ticket so CloudTrail explains itself later.
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

MAX_DURATION = 3600
DEFAULT_DURATION = 900


def build_request(role_arn: str, session_name: str, reason: str, ticket: str,
                  duration: int, mfa_serial: str | None, mfa_code: str | None) -> Dict[str, Any]:
    """Validate and shape the sts.assume_role call. Pure, so it can be tested."""
    if not role_arn or ":role/" not in role_arn:
        raise ValueError("--role must be a role ARN, not a user or a bare name")
    if not reason.strip():
        raise ValueError("--reason is required: the session tag is the audit trail")
    if not ticket.strip():
        raise ValueError("--ticket is required: link the access to a request")
    if duration < 900 or duration > MAX_DURATION:
        raise ValueError(f"--duration must be between 900 and {MAX_DURATION} seconds")
    if (mfa_serial is None) != (mfa_code is None):
        raise ValueError("--mfa-serial and --mfa-code go together")

    request: Dict[str, Any] = {
        "RoleArn": role_arn,
        "RoleSessionName": session_name,
        "DurationSeconds": duration,
        "Tags": [
            {"Key": "justification", "Value": reason.strip()[:256]},
            {"Key": "ticket", "Value": ticket.strip()[:64]},
        ],
    }
    if mfa_serial and mfa_code:
        request["SerialNumber"] = mfa_serial
        request["TokenCode"] = mfa_code
    return request


def session_record(response: Dict[str, Any], reason: str, ticket: str) -> Dict[str, Any]:
    """What gets logged: never the credentials themselves."""
    credentials = response.get("Credentials", {})
    expiry = credentials.get("Expiration")
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "assumed_role_arn": response.get("AssumedRoleUser", {}).get("Arn", ""),
        "session_name": response.get("AssumedRoleUser", {}).get("AssumedRoleId", ""),
        "expires_at": expiry.isoformat() if hasattr(expiry, "isoformat") else str(expiry),
        "reason": reason,
        "ticket": ticket,
    }


def write_credentials(path: str, response: Dict[str, Any], profile: str) -> None:
    """Write an AWS credentials file readable only by the owner."""
    credentials = response["Credentials"]
    lines = [
        f"[{profile}]",
        f"aws_access_key_id = {credentials['AccessKeyId']}",
        f"aws_secret_access_key = {credentials['SecretAccessKey']}",
        f"aws_session_token = {credentials['SessionToken']}",
    ]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True, help="ARN of the JIT role")
    parser.add_argument("--reason", required=True, help="why this access, in one line")
    parser.add_argument("--ticket", required=True, help="change or incident id")
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION,
                        help=f"seconds, 900 to {MAX_DURATION} (default {DEFAULT_DURATION})")
    parser.add_argument("--session-name", default="jit-session")
    parser.add_argument("--mfa-serial")
    parser.add_argument("--mfa-code")
    parser.add_argument("--log", default="logs/jit-sessions.jsonl")
    parser.add_argument("--write-credentials", metavar="PATH",
                        help="write a temporary AWS profile to PATH (chmod 600)")
    parser.add_argument("--profile-name", default="jit")
    args = parser.parse_args(argv)

    try:
        request = build_request(args.role, args.session_name, args.reason, args.ticket,
                                args.duration, args.mfa_serial, args.mfa_code)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    import boto3  # imported here so --help works without boto3 installed

    sts = boto3.client("sts")
    response = sts.assume_role(**request)
    record = session_record(response, args.reason, args.ticket)

    os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
    with open(args.log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")

    print(f"granted  {record['assumed_role_arn']}")
    print(f"expires  {record['expires_at']}  ({args.duration // 60} minutes)")
    print(f"ticket   {args.ticket}")
    print(f"reason   {args.reason}")
    if args.write_credentials:
        write_credentials(args.write_credentials, response, args.profile_name)
        print(f"credentials written to {args.write_credentials} (profile {args.profile_name})")
        print("delete that file when the session ends; it expires on its own regardless")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

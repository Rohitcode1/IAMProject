"""Check the JIT role still obeys its own rules.

Fails (exit 1) if the role allows sessions longer than an hour, if the trust
policy stops requiring MFA, if the justification tag is no longer required, or
if anything can assume it without a named principal. Run it in CI, and run it
after any IAM change.

    python3 scripts/check_guardrails.py --role JIT-Privileged-Access
    python3 scripts/check_guardrails.py --from-file iam/role-snapshot.json
"""
from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List

MAX_SESSION_SECONDS = 3600


def _statements(document: Dict[str, Any]) -> List[Dict[str, Any]]:
    statements = document.get("Statement", [])
    return statements if isinstance(statements, list) else [statements]


def _condition_values(statement: Dict[str, Any], operator: str, key: str) -> List[str]:
    block = statement.get("Condition", {}).get(operator, {})
    value = block.get(key)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def evaluate(role: Dict[str, Any]) -> List[str]:
    """Return a list of problems. Empty means the guardrails hold."""
    problems: List[str] = []
    name = role.get("RoleName", "(unnamed role)")

    duration = int(role.get("MaxSessionDuration", 3600))
    if duration > MAX_SESSION_SECONDS:
        problems.append(
            f"{name}: MaxSessionDuration is {duration}s, above the {MAX_SESSION_SECONDS}s ceiling"
        )

    for statement in _statements(role.get("AssumeRolePolicyDocument", {})):
        if statement.get("Effect") != "Allow":
            continue
        if "sts:AssumeRole" not in str(statement.get("Action", "")):
            continue

        principal = statement.get("Principal", {})
        if principal == "*" or principal.get("AWS") == "*":
            problems.append(f"{name}: trust policy allows any principal to assume the role")

        mfa = _condition_values(statement, "Bool", "aws:MultiFactorAuthPresent")
        if "true" not in [str(value).lower() for value in mfa]:
            problems.append(f"{name}: trust policy does not require MFA")

        justification = (_condition_values(statement, "StringLike", "aws:RequestTag/justification")
                         + _condition_values(statement, "StringEquals", "aws:RequestTag/justification"))
        if not justification:
            problems.append(f"{name}: trust policy does not require a justification session tag")

        ticket = _condition_values(statement, "Null", "aws:RequestTag/ticket")
        if "false" not in [str(value).lower() for value in ticket]:
            problems.append(f"{name}: trust policy does not require a ticket session tag")

        max_age = _condition_values(statement, "NumericLessThanEquals", "aws:MultiFactorAuthAge")
        if max_age and int(max_age[0]) > MAX_SESSION_SECONDS:
            problems.append(
                f"{name}: MFA auth age allowed for {max_age[0]}s, above the ceiling"
            )
    return problems


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", help="role name in the calling account")
    parser.add_argument("--from-file", help="JSON role snapshot, for offline checks and tests")
    args = parser.parse_args(argv)

    if args.from_file:
        with open(args.from_file, encoding="utf-8") as handle:
            role = json.load(handle)
    elif args.role:
        import boto3
        role = boto3.client("iam").get_role(RoleName=args.role)["Role"]
    else:
        parser.error("pass --role or --from-file")

    problems = evaluate(role)
    if problems:
        print("guardrails failed:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"{role.get('RoleName', 'role')}: guardrails hold "
          f"(<= {MAX_SESSION_SECONDS}s, MFA, justification and ticket required)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

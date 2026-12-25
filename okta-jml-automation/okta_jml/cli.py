"""Command line entry point.

    python -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run
    OKTA_ORG_URL=https://dev-000000.okta.com OKTA_API_TOKEN=xxx \
        python -m okta_jml.cli --csv changes.csv --audit-log logs/run.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List

from .audit import AuditLog
from .client import OktaClient
from .lifecycle import LifecycleRunner, read_changes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="okta-jml",
        description="Apply joiner, mover and leaver changes to Okta from a CSV.",
    )
    parser.add_argument("--csv", required=True, help="HR change file (see data/sample_lifecycle.csv)")
    parser.add_argument("--dry-run", action="store_true",
                        help="plan only: print the API calls, change nothing")
    parser.add_argument("--audit-log", default="logs/audit.jsonl",
                        help="JSON Lines audit log to append to")
    parser.add_argument("--org-url", default=os.environ.get("OKTA_ORG_URL", ""),
                        help="Okta org URL (default: $OKTA_ORG_URL)")
    parser.add_argument("--token", default=os.environ.get("OKTA_API_TOKEN", ""),
                        help="Okta API token (default: $OKTA_API_TOKEN)")
    parser.add_argument("--json", action="store_true", help="machine-readable summary")
    return parser


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.dry_run and not (args.org_url and args.token):
        print("error: set OKTA_ORG_URL and OKTA_API_TOKEN, or pass --dry-run", file=sys.stderr)
        return 2

    changes = read_changes(args.csv)
    client = OktaClient(org_url=args.org_url or "https://example.okta.com",
                        token=args.token, dry_run=args.dry_run)
    audit = AuditLog(args.audit_log, dry_run=args.dry_run)
    runner = LifecycleRunner(client, audit)

    results = [runner.apply(change) for change in changes]

    if args.dry_run:
        for call in client.calls:
            print(f"  {call['method']:<6} {call['path']}")

    summary = audit.summary()
    if args.json:
        print(json.dumps({"results": results, "audit_summary": summary,
                          "api_calls": len(client.calls)}, indent=2))
    else:
        for result in results:
            print(f"{result['status']:<8} {result['action']:<7} {result['email']}")
        print(f"\n{len(changes)} change(s), {len(client.calls)} API call(s), "
              f"audit log: {args.audit_log}")
        print("summary: " + ", ".join(f"{k}={v}" for k, v in sorted(summary.items())))
        if args.dry_run:
            print("dry run: nothing was changed in Okta")
    return 0 if all(r["status"] != "failed" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

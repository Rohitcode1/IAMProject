"""Audit trail: one JSON line per lifecycle decision, plus a run summary."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List


class AuditLog:
    """Append-only JSON Lines audit log.

    Every entry records what was decided, for whom, why, and whether it was
    applied or only planned. This is the file you hand an auditor.
    """

    def __init__(self, path: str, dry_run: bool = False, run_id: str | None = None) -> None:
        self.path = path
        self.dry_run = dry_run
        self.run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.entries: List[Dict[str, Any]] = []
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def record(self, event: str, **fields: Any) -> Dict[str, Any]:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": self.run_id,
            "mode": "dry_run" if self.dry_run else "applied",
            "event": event,
            **fields,
        }
        self.entries.append(entry)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")
        return entry

    def summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for entry in self.entries:
            counts[entry["event"]] = counts.get(entry["event"], 0) + 1
        return counts

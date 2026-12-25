"""Joiner, mover and leaver logic against Okta.

Each row of the HR file becomes a ``Change``. ``apply`` runs the change and
writes one audit entry per API effect, so the log explains the outcome even
when a step fails halfway.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .audit import AuditLog
from .client import OktaClient, OktaError

VALID_ACTIONS = {"joiner", "mover", "leaver"}


@dataclass
class Change:
    action: str
    email: str
    first_name: str = ""
    last_name: str = ""
    department: str = ""
    title: str = ""
    manager_email: str = ""
    groups: List[str] = field(default_factory=list)
    employee_id: str = ""
    reason: str = ""

    @classmethod
    def from_row(cls, row: Dict[str, str]) -> "Change":
        action = (row.get("action") or "").strip().lower()
        if action not in VALID_ACTIONS:
            raise ValueError(f"unknown action {action!r} for {row.get('email')!r}")
        groups = [g.strip() for g in (row.get("groups") or "").split(";") if g.strip()]
        return cls(
            action=action,
            email=(row.get("email") or "").strip(),
            first_name=(row.get("first_name") or "").strip(),
            last_name=(row.get("last_name") or "").strip(),
            department=(row.get("department") or "").strip(),
            title=(row.get("title") or "").strip(),
            manager_email=(row.get("manager_email") or "").strip(),
            groups=groups,
            employee_id=(row.get("employee_id") or "").strip(),
            reason=(row.get("reason") or "").strip(),
        )


def read_changes(path: str) -> List[Change]:
    with open(path, newline="", encoding="utf-8") as handle:
        return [Change.from_row(row) for row in csv.DictReader(handle)]


class LifecycleRunner:
    def __init__(self, client: OktaClient, audit: AuditLog) -> None:
        self.client = client
        self.audit = audit

    # ------------------------------------------------------------- dispatch
    def apply(self, change: Change) -> Dict[str, Any]:
        self.audit.record(
            "change_received",
            action=change.action,
            email=change.email,
            reason=change.reason,
            groups=change.groups,
        )
        try:
            if change.action == "joiner":
                return self._joiner(change)
            if change.action == "mover":
                return self._mover(change)
            return self._leaver(change)
        except OktaError as error:
            self.audit.record(
                "change_failed", action=change.action, email=change.email, error=str(error)
            )
            return {"email": change.email, "action": change.action, "status": "failed",
                    "error": str(error)}

    # ---------------------------------------------------------------- joiner
    def _joiner(self, change: Change) -> Dict[str, Any]:
        existing = self.client.get_user(change.email)
        if existing and not existing.get("_dry_run"):
            self.audit.record(
                "user_exists", email=change.email, user_id=existing.get("id"),
                note="joiner skipped: user already in Okta",
            )
            return {"email": change.email, "action": "joiner", "status": "skipped"}

        profile = {
            "firstName": change.first_name,
            "lastName": change.last_name,
            "email": change.email,
            "login": change.email,
            "department": change.department,
            "title": change.title,
            "employeeNumber": change.employee_id,
        }
        if change.manager_email:
            profile["managerId"] = change.manager_email

        user = self.client.create_user(profile, activate=False) or {}
        user_id = user.get("id", "")
        self.audit.record("user_created", email=change.email, user_id=user_id,
                          profile=profile)

        self.client.activate_user(user_id)
        self.audit.record("user_activated", email=change.email, user_id=user_id)

        for group_name in change.groups:
            group = self.client.get_group_by_name(group_name)
            if not group:
                self.audit.record("group_missing", email=change.email, group=group_name,
                                  note="group not found in Okta, access not granted")
                continue
            self.client.add_user_to_group(group["id"], user_id)
            self.audit.record("group_added", email=change.email, group=group_name,
                              group_id=group["id"], basis="joiner profile")

        return {"email": change.email, "action": "joiner", "status": "applied",
                "user_id": user_id, "groups": change.groups}

    # ----------------------------------------------------------------- mover
    def _mover(self, change: Change) -> Dict[str, Any]:
        user = self.client.get_user(change.email)
        if not user:
            self.audit.record("user_missing", email=change.email,
                              note="mover skipped: user not in Okta")
            return {"email": change.email, "action": "mover", "status": "skipped"}
        user_id = user["id"]

        if change.department or change.title:
            profile = {k: v for k, v in
                       {"department": change.department, "title": change.title}.items() if v}
            self.client.update_user(user_id, profile)
            self.audit.record("user_updated", email=change.email, profile=profile)

        current = {g.get("profile", {}).get("name") for g in
                   self.client.list_user_groups(user_id)}
        target = set(change.groups)
        to_add = sorted(target - current)
        to_remove = sorted(current - target)

        for group_name in to_add:
            group = self.client.get_group_by_name(group_name)
            if not group:
                self.audit.record("group_missing", email=change.email, group=group_name,
                                  note="group not found in Okta, access not granted")
                continue
            self.client.add_user_to_group(group["id"], user_id)
            self.audit.record("group_added", email=change.email, group=group_name,
                              group_id=group["id"], basis="mover new role")

        for group_name in to_remove:
            group = self.client.get_group_by_name(group_name)
            if not group:
                continue
            self.client.remove_user_from_group(group["id"], user_id)
            self.audit.record("group_removed", email=change.email, group=group_name,
                              group_id=group["id"], basis="mover left role")

        return {"email": change.email, "action": "mover", "status": "applied",
                "user_id": user_id, "groups_added": to_add, "groups_removed": to_remove}

    # ---------------------------------------------------------------- leaver
    def _leaver(self, change: Change) -> Dict[str, Any]:
        user = self.client.get_user(change.email)
        if not user:
            self.audit.record("user_missing", email=change.email,
                              note="leaver skipped: user not in Okta")
            return {"email": change.email, "action": "leaver", "status": "skipped"}
        user_id = user["id"]

        # Kill live sessions first: a deactivated account with an active
        # session is still a way in.
        self.client.end_user_sessions(user_id)
        self.audit.record("sessions_ended", email=change.email, user_id=user_id)

        removed = []
        for group in self.client.list_user_groups(user_id):
            name = group.get("profile", {}).get("name", "")
            self.client.remove_user_from_group(group["id"], user_id)
            removed.append(name)
            self.audit.record("group_removed", email=change.email, group=name,
                              group_id=group["id"], basis="leaver, all access removed")

        self.client.deactivate_user(user_id)
        self.audit.record("user_deactivated", email=change.email, user_id=user_id)

        return {"email": change.email, "action": "leaver", "status": "applied",
                "user_id": user_id, "groups_removed": removed}

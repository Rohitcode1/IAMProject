"""In-memory stand-in for the Okta endpoints this tool uses.

Lets the whole joiner-mover-leaver flow be tested without a tenant.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


class FakeOkta:
    def __init__(self) -> None:
        self.users: Dict[str, Dict[str, Any]] = {}       # email -> user
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.groups: Dict[str, Dict[str, Any]] = {}      # id -> group
        self.memberships: Dict[str, set] = {}            # user_id -> {group_id}
        self.sessions_ended: List[str] = []
        self.mutations: List[str] = []
        self._next = 0

    # ----------------------------------------------------------- helpers
    def add_group(self, name: str) -> str:
        for group in self.groups.values():
            if group["profile"]["name"] == name:
                return group["id"]
        self._next += 1
        group_id = f"00g{self._next:04d}"
        self.groups[group_id] = {"id": group_id, "profile": {"name": name}}
        return group_id

    def add_user(self, email: str, groups: Optional[List[str]] = None,
                 status: str = "ACTIVE") -> str:
        self._next += 1
        user_id = f"00u{self._next:04d}"
        user = {"id": user_id, "status": status,
                "profile": {"email": email, "login": email}}
        self.users[email] = user
        self.by_id[user_id] = user
        self.memberships[user_id] = set()
        for name in groups or []:
            group_id = self.add_group(name)
            self.memberships[user_id].add(group_id)
        return user_id

    def groups_of(self, email: str) -> List[str]:
        user_id = self.users[email]["id"]
        return sorted(self.groups[g]["profile"]["name"] for g in self.memberships[user_id])

    # --------------------------------------------------------- transport
    def __call__(self, method, url, headers, params, body, timeout
                 ) -> Tuple[int, Dict[str, str], str]:
        path = urlparse(url).path
        query = params or {}

        if method == "GET" and path == "/api/v1/groups":
            name = (query.get("q") or "").lower()
            found = [g for g in self.groups.values()
                     if name in g["profile"]["name"].lower()]
            return 200, {}, json.dumps(found)

        match = re.fullmatch(r"/api/v1/users/([^/]+)", path)
        if method == "GET" and match:
            user = self.users.get(match.group(1))
            return (200, {}, json.dumps(user)) if user else (404, {}, "")

        if method == "POST" and path == "/api/v1/users":
            profile = body["profile"]
            user_id = self.add_user(profile["email"], status="STAGED")
            self.by_id[user_id]["profile"].update(profile)
            self.mutations.append(f"create:{profile['email']}")
            return 200, {}, json.dumps(self.by_id[user_id])

        match = re.fullmatch(r"/api/v1/users/([^/]+)/lifecycle/activate", path)
        if method == "POST" and match:
            self.by_id[match.group(1)]["status"] = "ACTIVE"
            self.mutations.append(f"activate:{match.group(1)}")
            return 200, {}, json.dumps(self.by_id[match.group(1)])

        match = re.fullmatch(r"/api/v1/users/([^/]+)/lifecycle/deactivate", path)
        if method == "POST" and match:
            self.by_id[match.group(1)]["status"] = "DEPROVISIONED"
            self.mutations.append(f"deactivate:{match.group(1)}")
            return 200, {}, "{}"

        match = re.fullmatch(r"/api/v1/users/([^/]+)/sessions", path)
        if method == "DELETE" and match:
            self.sessions_ended.append(match.group(1))
            self.mutations.append(f"sessions:{match.group(1)}")
            return 204, {}, ""

        match = re.fullmatch(r"/api/v1/users/([^/]+)/groups", path)
        if method == "GET" and match:
            ids = self.memberships.get(match.group(1), set())
            return 200, {}, json.dumps([self.groups[g] for g in sorted(ids)])

        match = re.fullmatch(r"/api/v1/groups/([^/]+)/users/([^/]+)", path)
        if match:
            group_id, user_id = match.group(1), match.group(2)
            if method == "PUT":
                self.memberships.setdefault(user_id, set()).add(group_id)
                self.mutations.append(f"add:{user_id}:{group_id}")
                return 204, {}, ""
            if method == "DELETE":
                self.memberships.setdefault(user_id, set()).discard(group_id)
                self.mutations.append(f"remove:{user_id}:{group_id}")
                return 204, {}, ""

        match = re.fullmatch(r"/api/v1/users/([^/]+)", path)
        if method == "POST" and match:
            self.by_id[match.group(1)]["profile"].update(body["profile"])
            self.mutations.append(f"update:{match.group(1)}")
            return 200, {}, json.dumps(self.by_id[match.group(1)])

        return 400, {}, json.dumps({"error": f"unhandled {method} {path}"})

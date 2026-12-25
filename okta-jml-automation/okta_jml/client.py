"""Okta API client: retries, pagination, rate-limit handling, dry-run mode."""
from __future__ import annotations

import json
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional


class OktaError(Exception):
    """A non-retryable error returned by Okta."""

    def __init__(self, status: int, message: str, body: str = "") -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.body = body


class OktaClient:
    """Minimal Okta API client.

    ``transport`` is injectable so tests can run the whole lifecycle against an
    in-memory fake instead of a live tenant. It must have the signature
    ``transport(method, url, headers, params, body, timeout) -> (status, headers, text)``.
    """

    def __init__(
        self,
        org_url: str,
        token: str,
        transport: Optional[Callable[..., Any]] = None,
        timeout: int = 30,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
        dry_run: bool = False,
    ) -> None:
        if not dry_run and not token:
            raise ValueError("An Okta API token is required unless dry_run is set")
        self.org_url = org_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.max_retries = max_retries
        self._sleep = sleep
        self.dry_run = dry_run
        self.transport = transport or self._requests_transport
        self.calls: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------ HTTP
    @staticmethod
    def _requests_transport(method, url, headers, params, body, timeout):
        import requests  # imported lazily so dry runs need no dependency

        resp = requests.request(
            method, url, headers=headers, params=params, json=body, timeout=timeout
        )
        return resp.status_code, dict(resp.headers), resp.text

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.org_url}{path}"
        self.calls.append({"method": method, "path": path, "params": params, "body": body})

        # Dry run: never write. Reads still go to Okta when a token is set, so
        # the plan reflects who is actually in the tenant today.
        if self.dry_run and (method != "GET" or not self.token):
            return self._dry_run_response(method, path)

        headers = {
            "Authorization": f"SSWS {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        attempt = 0
        while True:
            status, resp_headers, text = self.transport(
                method, url, headers, params, body, self.timeout
            )
            if status == 429 or 500 <= status < 600:
                attempt += 1
                if attempt > self.max_retries:
                    raise OktaError(status, "retries exhausted", text)
                wait = _retry_after(resp_headers, default=2 ** attempt)
                self._sleep(wait)
                continue
            if 200 <= status < 300:
                return json.loads(text) if text else None
            if status == 404:
                return None
            raise OktaError(status, text[:400], text)

    def _dry_run_response(self, method: str, path: str) -> Any:
        """Synthetic responses so a dry run can walk the full flow."""
        if method == "GET":
            if path.endswith("/groups") or path == "/api/v1/groups":
                return []
            if path.startswith("/api/v1/users/"):
                if path.count("/") == 4:
                    # Offline plan: no tenant to read, so report an unknown
                    # user and let the caller plan optimistically.
                    return {"id": "00u-dry-run", "status": "ACTIVE", "_dry_run": True,
                            "profile": {"email": path.rsplit("/", 1)[-1]}}
                return []
            return None
        if path.startswith("/api/v1/users") and method == "POST" and "?" in path:
            return {"id": "00u-dry-run", "status": "STAGED"}
        if path.startswith("/api/v1/users/") and method == "POST":
            return {"id": "00u-dry-run", "status": "ACTIVE"}
        return {}

    # ----------------------------------------------------------------- users
    def get_user(self, email: str) -> Optional[Dict[str, Any]]:
        user = self._request("GET", f"/api/v1/users/{urllib.parse.quote(email, safe=chr(64))}")
        return user if isinstance(user, dict) else None

    def create_user(self, profile: Dict[str, Any], activate: bool = False) -> Dict[str, Any]:
        suffix = "?activate=true" if activate else "?activate=false"
        return self._request("POST", f"/api/v1/users{suffix}", body={"profile": profile})

    def activate_user(self, user_id: str) -> Dict[str, Any]:
        return self._request(
            "POST", f"/api/v1/users/{user_id}/lifecycle/activate?sendEmail=false"
        )

    def deactivate_user(self, user_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/api/v1/users/{user_id}/lifecycle/deactivate")

    def update_user(self, user_id: str, profile: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", f"/api/v1/users/{user_id}", body={"profile": profile})

    def end_user_sessions(self, user_id: str) -> Any:
        return self._request("DELETE", f"/api/v1/users/{user_id}/sessions")

    # ---------------------------------------------------------------- groups
    def list_groups(self, query: Optional[str] = None) -> List[Dict[str, Any]]:
        params = {"q": query} if query else None
        out: List[Dict[str, Any]] = []
        path = "/api/v1/groups"
        while True:
            page = self._request("GET", path, params=params) or []
            if not isinstance(page, list):
                return out
            out.extend(page)
            if len(page) < 200:
                return out
            path = f"/api/v1/groups?after={page[-1]['id']}"
            params = None

    def get_group_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        if self.dry_run:
            self.calls.append({"method": "GET", "path": f"/api/v1/groups?q={name}",
                               "params": {"q": name}, "body": None})
            return {"id": f"00g-dry-run-{name}", "profile": {"name": name}}
        for group in self.list_groups(query=name):
            if group.get("profile", {}).get("name") == name:
                return group
        return None

    def list_user_groups(self, user_id: str) -> List[Dict[str, Any]]:
        groups = self._request("GET", f"/api/v1/users/{user_id}/groups")
        return groups if isinstance(groups, list) else []

    def add_user_to_group(self, group_id: str, user_id: str) -> Any:
        return self._request("PUT", f"/api/v1/groups/{group_id}/users/{user_id}")

    def remove_user_from_group(self, group_id: str, user_id: str) -> Any:
        return self._request("DELETE", f"/api/v1/groups/{group_id}/users/{user_id}")

    # ------------------------------------------------------------------ apps
    def list_group_apps(self, group_id: str) -> List[Dict[str, Any]]:
        apps = self._request("GET", f"/api/v1/groups/{group_id}/apps")
        return apps if isinstance(apps, list) else []


def _retry_after(headers: Dict[str, str], default: float) -> float:
    for key, value in headers.items():
        if key.lower() == "x-rate-limit-reset":
            try:
                return max(1.0, float(value) - time.time() + 1)
            except (TypeError, ValueError):
                return default
    return default

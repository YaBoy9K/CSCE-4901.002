"""HTTP client for the Scenario Manager. The backend's ONLY way to reach a lab.

Owner: Muddabir Masood (branch muddabir/scenario-manager-integration).
No docker imports, no Docker socket, no shell-outs: just HTTP.
Settings: DNE_MANAGER_URL (default http://127.0.0.1:9000), DNE_MANAGER_TOKEN.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class ManagerError(Exception):
    """The manager answered with an error."""

    def __init__(self, status: int, code: str, detail: str, body: dict | None = None):
        super().__init__(detail)
        self.status, self.code, self.detail, self.body = status, code, detail, body or {}


class ManagerUnavailable(ManagerError):
    """The manager could not be reached (down, wrong URL, timeout)."""

    def __init__(self, detail: str):
        super().__init__(0, "manager_unavailable", detail)


class ManagerClient:
    def __init__(self, base_url: str, token: str = "", transport=None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        # transport(method, path, headers, timeout) -> (http_status, dict); injectable for tests
        self._transport = transport or self._http

    @classmethod
    def from_env(cls) -> "ManagerClient":
        return cls(os.environ.get("DNE_MANAGER_URL", "http://127.0.0.1:9000"),
                   os.environ.get("DNE_MANAGER_TOKEN", ""))

    def _http(self, method, path, headers, timeout):
        request = urllib.request.Request(self.base_url + path, method=method, headers=headers,
                                         data=b"" if method == "POST" else None)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read() or b"{}")
            except ValueError:
                return exc.code, {}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ManagerUnavailable(f"Scenario Manager not reachable at {self.base_url}: {exc}") from exc

    def _call(self, method: str, path: str, timeout: float = 60) -> dict:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Manager-Token"] = self.token
        status, body = self._transport(method, path, headers, timeout)
        if status >= 400:
            raise ManagerError(status, body.get("error", "manager_error"), body.get("detail", f"HTTP {status}"), body)
        return body

    def launch(self, attempt_id: int) -> dict:
        return self._call("POST", f"/labs/{attempt_id}/launch", timeout=600)

    def reset(self, attempt_id: int) -> dict:
        return self._call("POST", f"/labs/{attempt_id}/reset", timeout=180)

    def validate(self, attempt_id: int) -> dict:
        return self._call("POST", f"/labs/{attempt_id}/validate", timeout=90)

    def status(self, attempt_id: int) -> dict:
        return self._call("GET", f"/labs/{attempt_id}/status", timeout=15)

    def stop(self, attempt_id: int) -> dict:
        return self._call("POST", f"/labs/{attempt_id}/stop", timeout=120)

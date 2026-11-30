"""Lab state machine: one live DNS lab at a time (Sprint 3 scope).

Owner: Zion Welsh (branch zion/scenario-manager).
Decides who owns the single lab slot and what each operation is allowed to do.
It never imports docker; all lab work goes through a runner.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .config import Config
from .runner import RunnerError

ACTIVE_STATES = {"launching", "running", "resetting"}


class LabError(Exception):
    status = 400
    code = "lab_error"

    def __init__(self, detail: str, **extra):
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class LabBusy(LabError):
    status = 409
    code = "lab_busy"


class LabNotReady(LabError):
    status = 409
    code = "lab_not_ready"


class NoLab(LabError):
    status = 404
    code = "no_lab"


class RunnerFailed(LabError):
    status = 502
    code = "runner_error"


class LabManager:
    def __init__(self, config: Config, runner):
        self.config = config
        self.runner = runner
        self._lock = threading.RLock()
        self._state = {"owner": None, "state": "not_created"}
        self._load()

    # ---- persistence -------------------------------------------------
    def _load(self):
        path = Path(self.config.state_file)
        try:
            saved = json.loads(path.read_text())
            owner, state = saved.get("owner"), saved.get("state", "not_created")
        except (OSError, ValueError):
            return
        # Reconcile with reality after a restart.
        if state in ACTIVE_STATES:
            try:
                alive = self.runner.is_running()
            except RunnerError:
                alive = False
            state = "running" if (alive and state == "running") else ("stopped" if state == "running" else "failed")
        self._state = {"owner": owner, "state": state}

    def _save(self):
        path = Path(self.config.state_file)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._state))
        except OSError:
            pass  # state persistence is best-effort

    def _set(self, owner, state):
        self._state = {"owner": owner, "state": state}
        self._save()

    # ---- views -------------------------------------------------------
    def _ssh(self) -> dict:
        c = self.config
        return {"host": c.ssh_host, "port": c.ssh_port, "user": c.ssh_user, "password": c.ssh_password}

    def view(self, attempt_id: int) -> dict:
        with self._lock:
            owner, state = self._state["owner"], self._state["state"]
        if owner != attempt_id:
            return {"attempt_id": attempt_id, "state": "not_created", "ssh": None,
                    "lab_busy": state in ACTIVE_STATES, "busy_attempt_id": owner if state in ACTIVE_STATES else None}
        return {"attempt_id": attempt_id, "state": state,
                "ssh": self._ssh() if state in ("running", "resetting") else None,
                "lab_busy": False, "busy_attempt_id": None}

    def status(self, attempt_id: int) -> dict:
        return self.view(attempt_id)

    # ---- operations --------------------------------------------------
    def launch(self, attempt_id: int) -> dict:
        with self._lock:
            owner, state = self._state["owner"], self._state["state"]
            if state in ACTIVE_STATES:
                if owner == attempt_id and state == "running":
                    return self.view(attempt_id)   # already running for this attempt
                raise LabBusy(f"A lab is already in use by attempt {owner}.", busy_attempt_id=owner)
            self._set(attempt_id, "launching")
        try:
            self.runner.launch()
        except RunnerError as exc:
            with self._lock:
                self._set(attempt_id, "failed")
            raise RunnerFailed(str(exc)) from exc
        with self._lock:
            self._set(attempt_id, "running")
        return self.view(attempt_id)

    def _require_running(self, attempt_id: int):
        with self._lock:
            owner, state = self._state["owner"], self._state["state"]
        if owner != attempt_id or state in ("not_created", "stopped"):
            raise NoLab(f"Attempt {attempt_id} has no running lab.")
        if state != "running":
            raise LabNotReady(f"The lab is {state}; try again once it is running.", state=state)

    def reset(self, attempt_id: int) -> dict:
        """Return the lab to its original broken state (not 'fix DNS')."""
        self._require_running(attempt_id)
        with self._lock:
            self._set(attempt_id, "resetting")
        try:
            self.runner.reset_to_broken()
        except RunnerError as exc:
            with self._lock:
                self._set(attempt_id, "failed")
            raise RunnerFailed(str(exc)) from exc
        with self._lock:
            self._set(attempt_id, "running")
        return self.view(attempt_id)

    def validate(self, attempt_id: int) -> dict:
        self._require_running(attempt_id)
        try:
            return self.runner.validate()
        except RunnerError as exc:
            raise RunnerFailed(str(exc)) from exc

    def stop(self, attempt_id: int) -> dict:
        with self._lock:
            owner, state = self._state["owner"], self._state["state"]
            if owner != attempt_id or state in ("not_created", "stopped"):
                raise NoLab(f"Attempt {attempt_id} has no lab to stop.")
            if state in ("launching", "resetting"):
                raise LabNotReady(f"The lab is {state}; try again in a moment.", state=state)
        try:
            self.runner.stop()
        except RunnerError as exc:
            with self._lock:
                self._set(attempt_id, "failed")
            raise RunnerFailed(str(exc)) from exc
        with self._lock:
            self._set(attempt_id, "stopped")
        return self.view(attempt_id)

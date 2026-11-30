"""Business logic: assignments, attempts, lab actions, validation, dashboard.

Owner: Muddabir Masood (branch muddabir/scenario-manager-integration).
Plain functions that take a database connection and a ManagerClient, so they
can be tested without a web server or a lab.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from .manager_client import ManagerClient, ManagerError, ManagerUnavailable

ATTENTION_MINUTES = int(os.environ.get("DNE_ATTENTION_MINUTES", "30"))


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(detail)
        self.status_code, self.code, self.detail = status_code, code, detail


def utcnow() -> datetime:  # tests patch this
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _clock(dt: datetime) -> str:
    return dt.astimezone().strftime("%I:%M %p").lstrip("0")


# ---------------------------------------------------------------- manager errors
def _manager_call(fn, *args):
    try:
        return fn(*args)
    except ManagerUnavailable as exc:
        raise ApiError(502, "manager_unavailable", "The lab service is not reachable. Try again shortly.") from exc
    except ManagerError as exc:
        if exc.code == "lab_busy":
            raise ApiError(409, "lab_busy", "Another student's lab is in use. Only one lab can run at a time; try again soon.") from exc
        if exc.code in ("no_lab", "lab_not_ready"):
            raise ApiError(409, "lab_not_running", exc.detail) from exc
        if exc.status == 401:
            raise ApiError(502, "manager_unauthorized", "The backend is not authorised to use the lab service.") from exc
        raise ApiError(502, "manager_error", exc.detail) from exc


# ---------------------------------------------------------------- events
EVENT_LABELS = {
    "lab_launched": ("Lab launched", "The isolated DNS lab is running."),
    "lab_reset": ("Lab reset", "The lab was returned to its original broken state."),
    "lab_stopped": ("Lab stopped", "The lab was shut down."),
    "diagnosis_submitted": ("Diagnosis submitted", "The student submitted a root cause and fix."),
    "validation_failed": ("Validation failed", "Automated validation found the problem is not fixed yet."),
    "validation_passed": ("Validation passed", "Automated validation passed."),
}


def _add_event(conn, attempt_id: int, event_type: str, now: datetime, description: str | None = None):
    label, default_desc = EVENT_LABELS[event_type]
    conn.execute(
        "INSERT INTO progress_events (attempt_id, event_type, label, description, timestamp, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (attempt_id, event_type, label, description or default_desc, _clock(now), _iso(now)),
    )
    conn.execute("UPDATE attempts SET last_activity_at = ? WHERE id = ?", (_iso(now), attempt_id))


def _progress(event_types: set[str]) -> int:
    if "validation_passed" in event_types:
        return 100
    if "validation_failed" in event_types:
        return 80
    if "diagnosis_submitted" in event_types:
        return 60
    if "lab_launched" in event_types:
        return 25
    return 0


def _refresh_progress(conn, attempt_id: int):
    types = {r["event_type"] for r in conn.execute("SELECT event_type FROM progress_events WHERE attempt_id = ?", (attempt_id,))}
    conn.execute("UPDATE attempts SET progress = ? WHERE id = ?", (_progress(types), attempt_id))


# ---------------------------------------------------------------- lookups
def _attempt(conn, attempt_id: int) -> sqlite3.Row:
    row = conn.execute(
        """SELECT a.*, asg.student_name, asg.scenario_id, s.title AS scenario_title,
                  s.problem_description, s.difficulty
           FROM attempts a JOIN assignments asg ON asg.id = a.assignment_id
           JOIN scenarios s ON s.id = asg.scenario_id WHERE a.id = ?""",
        (attempt_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "attempt_not_found", f"Attempt {attempt_id} does not exist.")
    return row


def _latest_submission(conn, attempt_id: int):
    return conn.execute("SELECT * FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", (attempt_id,)).fetchone()


# ---------------------------------------------------------------- views
def _ssh_command(row) -> str | None:
    if row["lab_state"] in ("running", "resetting") and row["ssh_host"] and row["ssh_port"]:
        return f"ssh {row['ssh_user'] or 'student'}@{row['ssh_host']} -p {row['ssh_port']}"
    return None


def attempt_view(conn, attempt_id: int) -> dict:
    """What the student UI sees. No validator internals."""
    row = _attempt(conn, attempt_id)
    live = row["lab_state"] in ("running", "resetting")
    sub = _latest_submission(conn, attempt_id)
    return {
        "id": row["id"],
        "assignment_id": row["assignment_id"],
        "student_name": row["student_name"],
        "scenario_title": row["scenario_title"],
        "problem_description": row["problem_description"],
        "status": row["status"],
        "progress": row["progress"],
        "lab_state": row["lab_state"],
        "ssh_host": row["ssh_host"] if live else None,
        "ssh_port": row["ssh_port"] if live else None,
        "ssh_user": row["ssh_user"] if live else None,
        "ssh_password": row["ssh_password"] if live else None,
        "ssh_command": _ssh_command(row),
        "validation_status": row["validation_status"] or "not_submitted",
        "validation": {
            "status": row["validation_status"] or "not_submitted",
            "message": row["validation_message"],
            "checked_at": row["validation_checked_at"],
            "attempts": row["validation_count"],
        },
        "diagnosis_submitted": sub is not None,
    }


# ---------------------------------------------------------------- assignments
def list_scenarios(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM scenarios ORDER BY id")]


def create_assignment(conn, scenario_id: int, student_name: str, due_date: str | None) -> dict:
    name = (student_name or "").strip()
    if not name:
        raise ApiError(400, "invalid_assignment", "Student name is required.")
    if conn.execute("SELECT 1 FROM scenarios WHERE id = ?", (scenario_id,)).fetchone() is None:
        raise ApiError(404, "scenario_not_found", f"Scenario {scenario_id} does not exist.")
    cur = conn.execute(
        "INSERT INTO assignments (scenario_id, student_name, status, due_date, created_at) VALUES (?, ?, 'assigned', ?, ?)",
        (scenario_id, name, (due_date or "").strip() or None, _iso(utcnow())),
    )
    return list_assignments(conn, assignment_id=cur.lastrowid)[0]


def list_assignments(conn, student: str | None = None, assignment_id: int | None = None) -> list[dict]:
    sql = """SELECT asg.*, s.title AS scenario_title, s.difficulty, s.problem_description
             FROM assignments asg JOIN scenarios s ON s.id = asg.scenario_id WHERE 1=1"""
    params: list = []
    if student:
        sql += " AND lower(asg.student_name) = lower(?)"
        params.append(student.strip())
    if assignment_id is not None:
        sql += " AND asg.id = ?"
        params.append(assignment_id)
    out = []
    for row in conn.execute(sql + " ORDER BY asg.id", params).fetchall():
        item = dict(row)
        latest = conn.execute("SELECT id, status, lab_state FROM attempts WHERE assignment_id = ? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        item["attempt_id"] = latest["id"] if latest else None
        item["attempt_status"] = latest["status"] if latest else None
        item["lab_state"] = latest["lab_state"] if latest else None
        out.append(item)
    return out


def list_students(conn) -> list[str]:
    return [r["student_name"] for r in conn.execute("SELECT DISTINCT student_name FROM assignments ORDER BY lower(student_name)")]


# ---------------------------------------------------------------- attempts
def create_attempt(conn, assignment_id: int) -> dict:
    if conn.execute("SELECT 1 FROM assignments WHERE id = ?", (assignment_id,)).fetchone() is None:
        raise ApiError(404, "assignment_not_found", f"Assignment {assignment_id} does not exist.")
    open_attempt = conn.execute(
        "SELECT id FROM attempts WHERE assignment_id = ? AND status != 'completed' ORDER BY id DESC LIMIT 1", (assignment_id,)
    ).fetchone()
    if open_attempt:  # idempotent: reuse the attempt in progress
        return attempt_view(conn, open_attempt["id"])
    now = _iso(utcnow())
    cur = conn.execute(
        "INSERT INTO attempts (assignment_id, status, progress, created_at, last_activity_at, lab_state) VALUES (?, 'not_started', 0, ?, ?, 'not_created')",
        (assignment_id, now, now),
    )
    return attempt_view(conn, cur.lastrowid)


def launch(conn, mgr: ManagerClient, attempt_id: int) -> dict:
    row = _attempt(conn, attempt_id)
    if row["status"] == "completed":
        raise ApiError(409, "attempt_completed", "This attempt is already completed.")
    result = _manager_call(mgr.launch, attempt_id)
    ssh = result.get("ssh") or {}
    now = utcnow()
    first_launch = row["lab_state"] != "running"
    conn.execute(
        """UPDATE attempts SET status = 'in-progress', lab_state = ?, ssh_host = ?, ssh_port = ?, ssh_user = ?, ssh_password = ?,
               started_at = COALESCE(started_at, ?) WHERE id = ?""",
        (result.get("state", "running"), ssh.get("host"), ssh.get("port"), ssh.get("user"), ssh.get("password"), _iso(now), attempt_id),
    )
    conn.execute("UPDATE assignments SET status = 'in-progress' WHERE id = ?", (row["assignment_id"],))
    if first_launch:
        _add_event(conn, attempt_id, "lab_launched", now)
        _refresh_progress(conn, attempt_id)
    return attempt_view(conn, attempt_id)


def reset(conn, mgr: ManagerClient, attempt_id: int) -> dict:
    row = _attempt(conn, attempt_id)
    if row["status"] == "completed":
        raise ApiError(409, "attempt_completed", "This attempt is already completed.")
    if row["lab_state"] != "running":
        raise ApiError(409, "lab_not_running", "Launch the lab before resetting it.")
    result = _manager_call(mgr.reset, attempt_id)
    now = utcnow()
    # A reset puts the fault back, so any earlier validation result no longer describes the lab.
    conn.execute(
        "UPDATE attempts SET lab_state = ?, validation_status = 'not_submitted', validation_message = NULL, validation_details = NULL WHERE id = ?",
        (result.get("state", "running"), attempt_id),
    )
    _add_event(conn, attempt_id, "lab_reset", now)
    return attempt_view(conn, attempt_id)


def submit_diagnosis(conn, attempt_id: int, root_cause: str, fix_applied: str) -> dict:
    row = _attempt(conn, attempt_id)
    if row["status"] == "completed":
        raise ApiError(409, "attempt_completed", "This attempt is already completed.")
    if not (root_cause or "").strip() or not (fix_applied or "").strip():
        raise ApiError(400, "invalid_submission", "Enter both the root cause and the fix applied.")
    now = utcnow()
    conn.execute(
        "INSERT INTO submissions (attempt_id, root_cause, fix_applied, submitted_at) VALUES (?, ?, ?, ?)",
        (attempt_id, root_cause.strip(), fix_applied.strip(), _iso(now)),
    )
    _add_event(conn, attempt_id, "diagnosis_submitted", now)
    _refresh_progress(conn, attempt_id)
    return attempt_view(conn, attempt_id)


FAIL_MESSAGES = {
    "dns_server_misconfigured": "The client is still not using the correct DNS server.",
    "dns_resolution_failed": "The DNS server setting looks right, but web.dne.local still does not resolve to the web server.",
}


def validate(conn, mgr: ManagerClient, attempt_id: int) -> dict:
    row = _attempt(conn, attempt_id)
    if row["status"] == "completed":
        raise ApiError(409, "attempt_completed", "This attempt is already completed.")
    if row["lab_state"] != "running":
        raise ApiError(409, "lab_not_running", "Launch the lab before requesting validation.")
    if _latest_submission(conn, attempt_id) is None:
        raise ApiError(409, "diagnosis_required", "Submit your root cause and fix before requesting validation.")

    result = _manager_call(mgr.validate, attempt_id)
    passed = result.get("status") == "pass"
    now = utcnow()
    message = ("DNS resolution is repaired: the lab client resolves web.dne.local correctly." if passed
               else FAIL_MESSAGES.get(result.get("error"), "Validation did not pass yet."))
    conn.execute(
        """UPDATE attempts SET validation_status = ?, validation_message = ?, validation_details = ?,
               validation_checked_at = ?, validation_count = validation_count + 1 WHERE id = ?""",
        ("pass" if passed else "fail", message, json.dumps(result), _iso(now), attempt_id),
    )
    if passed:
        conn.execute("UPDATE attempts SET status = 'completed', completed_at = ? WHERE id = ?", (_iso(now), attempt_id))
        conn.execute("UPDATE assignments SET status = 'completed' WHERE id = ?", (row["assignment_id"],))
        _add_event(conn, attempt_id, "validation_passed", now)
    else:
        conn.execute("UPDATE attempts SET status = 'in-progress' WHERE id = ?", (attempt_id,))
        _add_event(conn, attempt_id, "validation_failed", now)
    _refresh_progress(conn, attempt_id)
    if passed:
        _release_lab(conn, mgr, attempt_id, now)  # free the single lab slot
    return attempt_view(conn, attempt_id)


def _release_lab(conn, mgr, attempt_id: int, now: datetime):
    """Best effort: a failure here must not undo a PASS."""
    try:
        mgr.stop(attempt_id)
    except ManagerError:
        return
    conn.execute("UPDATE attempts SET lab_state = 'stopped' WHERE id = ?", (attempt_id,))
    _add_event(conn, attempt_id, "lab_stopped", now, "The lab was shut down after a passing validation.")


def stop(conn, mgr: ManagerClient, attempt_id: int) -> dict:
    row = _attempt(conn, attempt_id)
    if row["lab_state"] in ("not_created", "stopped"):
        return attempt_view(conn, attempt_id)
    _manager_call(mgr.stop, attempt_id)
    _add_event(conn, attempt_id, "lab_stopped", utcnow())
    conn.execute("UPDATE attempts SET lab_state = 'stopped' WHERE id = ?", (attempt_id,))
    return attempt_view(conn, attempt_id)


def status(conn, mgr: ManagerClient, attempt_id: int) -> dict:
    """Stored attempt data, with the lab state refreshed from the manager when reachable."""
    row = _attempt(conn, attempt_id)
    reachable = True
    if row["lab_state"] not in ("not_created", "stopped"):
        try:
            live = mgr.status(attempt_id)
            if live.get("state") != row["lab_state"]:
                new_state = "stopped" if live.get("state") == "not_created" else live.get("state")
                conn.execute("UPDATE attempts SET lab_state = ? WHERE id = ?", (new_state, attempt_id))
        except ManagerError:
            reachable = False
    view = attempt_view(conn, attempt_id)
    view["manager_reachable"] = reachable
    return view


# ---------------------------------------------------------------- dashboard
def _ago(dt: datetime | None, now: datetime) -> str:
    if dt is None:
        return "No activity yet"
    minutes = max(0, int((now - dt).total_seconds() // 60))
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hr ago"
    return f"{hours // 24} day{'s' if hours // 24 != 1 else ''} ago"


def _elapsed(start: datetime | None, end: datetime) -> str:
    if start is None:
        return "Not started"
    minutes = max(0, int((end - start).total_seconds() // 60))
    if minutes < 1:
        return "<1 min"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} hr {minutes % 60} min" if minutes % 60 else f"{minutes // 60} hr"


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p]
    return "".join(p[0].upper() for p in parts[:2]) or "ST"


STATUS_LABELS = {
    "not_started": "Not started", "in-progress": "In progress", "needs-attention": "Needs attention",
    "completed": "Completed", "error": "Error",
}
PENDING_STEPS = [("diagnosis_submitted", "Diagnosis submitted", "Waiting for the student to submit a root cause and fix."),
                 ("validation_passed", "Validation passed", "Validation runs when the student requests it.")]


def _timeline(events, attempt_status: str) -> list[dict]:
    items = [{"type": "warning" if e["event_type"] == "validation_failed" else "complete", "label": e["label"],
              "description": e["description"], "timestamp": e["timestamp"]} for e in events]
    if attempt_status in ("in-progress", "needs-attention", "not_started"):
        done = {e["event_type"] for e in events}
        first = True
        for key, label, description in PENDING_STEPS:
            if key in done:
                continue
            items.append({"type": "current" if first else "pending", "label": label, "description": description,
                          "timestamp": "In progress" if first else "Not started"})
            first = False
    return items


def dashboard(conn) -> dict:
    now = utcnow()
    attempts = []
    rows = conn.execute(
        """SELECT a.*, asg.student_name, s.title AS scenario FROM attempts a
           JOIN assignments asg ON asg.id = a.assignment_id JOIN scenarios s ON s.id = asg.scenario_id
           ORDER BY a.id DESC"""
    ).fetchall()
    for row in rows:
        last = _parse(row["last_activity_at"]) or _parse(row["created_at"])
        attempt_status = row["status"]
        if attempt_status == "in-progress" and last and now - last > timedelta(minutes=ATTENTION_MINUTES):
            attempt_status = "needs-attention"
        events = conn.execute("SELECT * FROM progress_events WHERE attempt_id = ? ORDER BY id", (row["id"],)).fetchall()
        sub = _latest_submission(conn, row["id"])
        end = _parse(row["completed_at"]) or now
        v_status = row["validation_status"] or "not_submitted"
        attempts.append({
            "id": f"attempt-{row['id']}",
            "attemptId": row["id"],
            "student": row["student_name"],
            "initials": _initials(row["student_name"]),
            "scenario": row["scenario"],
            "status": attempt_status,
            "statusLabel": STATUS_LABELS.get(attempt_status, attempt_status.replace("-", " ").title()),
            "labState": row["lab_state"],
            "progress": row["progress"],
            "lastActivity": _ago(last, now),
            "elapsed": _elapsed(_parse(row["started_at"]), end),
            "events": _timeline(events, attempt_status),
            "validation": {
                "status": v_status,
                "message": row["validation_message"],
                "attempts": row["validation_count"],
                "checkedAt": row["validation_checked_at"],
                "details": json.loads(row["validation_details"]) if row["validation_details"] else None,
            },
            "diagnosis": ({"rootCause": sub["root_cause"], "fixApplied": sub["fix_applied"], "submittedAt": sub["submitted_at"]}
                          if sub else None),
        })

    week_ago = now - timedelta(days=7)
    completed_week = sum(1 for r in rows if r["completed_at"] and _parse(r["completed_at"]) >= week_ago)
    return {
        "summary": {
            "activeLabs": sum(1 for r in rows if r["lab_state"] in ("running", "resetting")),
            "activeLabsTrend": "One lab at a time in Sprint 3",
            "studentsInProgress": sum(1 for a in attempts if a["status"] == "in-progress"),
            "studentsInProgressTrend": f"{len(attempts)} attempt(s) recorded",
            "completedThisWeek": completed_week,
            "completedThisWeekTrend": "Last 7 days",
            "needsAttention": sum(1 for a in attempts if a["status"] == "needs-attention"),
            "needsAttentionTrend": f"No activity for over {ATTENTION_MINUTES} min",
        },
        "attempts": attempts,
    }

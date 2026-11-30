"""Backend + Scenario Manager wired together over the manager's real HTTP contract.

The ManagerClient talks to the actual manager app (fake runner, no Docker) through
an in-process transport, so these tests exercise both sides of the contract.
"""
import ast
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import service
from app.database import init_db
from app.main import app as backend_app, get_manager
from app.manager_client import ManagerClient, ManagerUnavailable
from scenario_manager.api import create_app as create_manager_app
from scenario_manager.config import Config
from scenario_manager.runner import FakeRunner

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DNE_DB_PATH", str(tmp_path / "test.db"))
    cfg = Config(runner="fake", ssh_host="dne-lab.test", ssh_port=22001, state_file=tmp_path / "mgr.json")
    runner = FakeRunner()
    manager_http = TestClient(create_manager_app(cfg, runner))

    def transport(method, path, headers, timeout):
        r = manager_http.request(method, path, headers=headers)
        return r.status_code, r.json()

    backend_app.dependency_overrides[get_manager] = lambda: ManagerClient("http://manager.test", transport=transport)
    with TestClient(backend_app) as client:
        client.runner = runner
        client.manager_http = manager_http
        yield client
    backend_app.dependency_overrides.clear()


def assign(client, student="Maya Rodriguez"):
    r = client.post("/api/assignments", json={"scenario_id": 1, "student_name": student})
    assert r.status_code == 200, r.text
    return r.json()


def new_attempt(client, student="Maya Rodriguez"):
    a = assign(client, student)
    r = client.post("/api/attempts", json={"assignment_id": a["id"]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_full_dns_flow_end_to_end(env):
    client = env
    # Instructor assigns, student sees it
    assigned = assign(client)
    mine = client.get("/api/assignments?student=maya rodriguez").json()
    assert [a["id"] for a in mine] == [assigned["id"]]
    assert mine[0]["scenario_title"] == "DNS Resolution Failure" and mine[0]["attempt_id"] is None
    assert client.get("/api/students").json() == ["Maya Rodriguez"]

    # Student launches: gets the SSH info configured in the manager, never a hard-coded host
    attempt_id = client.post("/api/attempts", json={"assignment_id": assigned["id"]}).json()["id"]
    launched = client.post(f"/api/attempts/{attempt_id}/launch").json()
    assert launched["lab_state"] == "running" and launched["status"] == "in-progress"
    assert launched["ssh_command"] == "ssh student@dne-lab.test -p 22001"
    assert "192.168.4.105" not in str(launched)

    # Validation needs a diagnosis first
    early = client.post(f"/api/attempts/{attempt_id}/validate")
    assert early.status_code == 409 and early.json()["error"] == "diagnosis_required"

    client.post(f"/api/attempts/{attempt_id}/submit", json={"root_cause": "Wrong DNS server", "fix_applied": "Set nameserver 10.10.2.53"})
    failed = client.post(f"/api/attempts/{attempt_id}/validate").json()
    assert failed["validation"]["status"] == "fail" and failed["status"] == "in-progress"
    assert "details" not in failed["validation"]          # validator internals stay instructor-only

    # Reset returns to broken; fixing then passes
    client.runner.student_fix()
    client.post(f"/api/attempts/{attempt_id}/reset")
    assert client.runner.dns_server == "10.10.2.99"
    client.runner.student_fix()
    passed = client.post(f"/api/attempts/{attempt_id}/validate").json()
    assert passed["validation"]["status"] == "pass" and passed["status"] == "completed" and passed["progress"] == 100
    assert passed["lab_state"] == "stopped" and passed["ssh_command"] is None   # slot freed

    # Instructor sees the result
    dash = client.get("/api/instructor/dashboard").json()
    row = dash["attempts"][0]
    assert row["student"] == "Maya Rodriguez" and row["status"] == "completed"
    assert row["validation"]["status"] == "pass" and row["validation"]["details"]["resolved_ip"] == "10.10.2.80"
    assert row["diagnosis"]["rootCause"] == "Wrong DNS server"
    labels = [e["label"] for e in row["events"]]
    assert labels == ["Lab launched", "Diagnosis submitted", "Validation failed", "Lab reset", "Validation passed", "Lab stopped"]
    assert dash["summary"]["completedThisWeek"] == 1 and dash["summary"]["activeLabs"] == 0


def test_reset_clears_old_validation_result(env):
    client = env
    aid = new_attempt(client)
    client.post(f"/api/attempts/{aid}/launch")
    client.post(f"/api/attempts/{aid}/submit", json={"root_cause": "x", "fix_applied": "y"})
    client.post(f"/api/attempts/{aid}/validate")
    after = client.post(f"/api/attempts/{aid}/reset").json()
    assert after["validation"]["status"] == "not_submitted"


def test_second_student_gets_lab_busy_then_can_launch_after_stop(env):
    client = env
    a1, a2 = new_attempt(client, "Ana"), new_attempt(client, "Ben")
    client.post(f"/api/attempts/{a1}/launch")
    busy = client.post(f"/api/attempts/{a2}/launch")
    assert busy.status_code == 409 and busy.json()["error"] == "lab_busy"
    assert client.post(f"/api/attempts/{a1}/stop").json()["lab_state"] == "stopped"
    assert client.post(f"/api/attempts/{a2}/launch").status_code == 200


def test_negative_cases(env):
    client = env
    aid = new_attempt(client)
    assert client.post(f"/api/attempts/{aid}/validate").json()["error"] == "lab_not_running"
    assert client.post(f"/api/attempts/{aid}/reset").json()["error"] == "lab_not_running"
    for path in ("launch", "reset", "validate", "stop"):
        assert client.post(f"/api/attempts/999/{path}").status_code == 404
    assert client.get("/api/attempts/999/status").json()["error"] == "attempt_not_found"
    blank = client.post(f"/api/attempts/{aid}/submit", json={"root_cause": "  ", "fix_applied": "x"})
    assert blank.status_code == 400 and blank.json()["error"] == "invalid_submission"
    assert client.post("/api/assignments", json={"scenario_id": 1, "student_name": " "}).status_code == 400
    assert client.post("/api/assignments", json={"scenario_id": 99, "student_name": "Z"}).status_code == 404
    assert client.post("/api/attempts", json={"assignment_id": 99}).status_code == 404


def test_create_attempt_is_idempotent_until_completed(env):
    client = env
    a = assign(client)
    first = client.post("/api/attempts", json={"assignment_id": a["id"]}).json()["id"]
    assert client.post("/api/attempts", json={"assignment_id": a["id"]}).json()["id"] == first
    client.post(f"/api/attempts/{first}/launch")
    client.post(f"/api/attempts/{first}/submit", json={"root_cause": "x", "fix_applied": "y"})
    client.runner.student_fix()
    client.post(f"/api/attempts/{first}/validate")
    assert client.post(f"/api/attempts/{first}/launch").json()["error"] == "attempt_completed"
    assert client.post("/api/attempts", json={"assignment_id": a["id"]}).json()["id"] != first


def test_manager_down_returns_502(env):
    client = env
    aid = new_attempt(client)

    def down(method, path, headers, timeout):
        raise ManagerUnavailable("connection refused")

    backend_app.dependency_overrides[get_manager] = lambda: ManagerClient("http://nowhere.test", transport=down)
    r = client.post(f"/api/attempts/{aid}/launch")
    assert r.status_code == 502 and r.json()["error"] == "manager_unavailable"
    status = client.get(f"/api/attempts/{aid}/status")        # status degrades gracefully
    assert status.status_code == 200 and status.json()["lab_state"] == "not_created"


def test_status_refreshes_lab_state_from_manager(env):
    client = env
    aid = new_attempt(client)
    client.post(f"/api/attempts/{aid}/launch")
    live = client.get(f"/api/attempts/{aid}/status").json()
    assert live["lab_state"] == "running" and live["manager_reachable"] is True
    # The lab is stopped behind the backend's back; the next status call notices.
    client.manager_http.post(f"/labs/{aid}/stop")
    refreshed = client.get(f"/api/attempts/{aid}/status").json()
    assert refreshed["lab_state"] == "stopped" and refreshed["ssh_command"] is None


def test_needs_attention_after_inactivity(env, monkeypatch):
    client = env
    aid = new_attempt(client)
    client.post(f"/api/attempts/{aid}/launch")
    real_now = service.utcnow()
    monkeypatch.setattr(service, "utcnow", lambda: real_now + timedelta(minutes=45))
    row = client.get("/api/instructor/dashboard").json()["attempts"][0]
    assert row["status"] == "needs-attention" and row["lastActivity"] == "45 min ago"


def test_empty_database_dashboard_is_valid(env):
    dash = env.get("/api/instructor/dashboard").json()
    assert dash["attempts"] == [] and dash["summary"]["activeLabs"] == 0


def test_sprint2_database_is_upgraded_in_place(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setenv("DNE_DB_PATH", str(path))
    old = sqlite3.connect(path)
    old.executescript(
        """CREATE TABLE scenarios (id INTEGER PRIMARY KEY, title TEXT NOT NULL, difficulty TEXT NOT NULL, problem_description TEXT NOT NULL, fault_type TEXT NOT NULL);
           CREATE TABLE assignments (id INTEGER PRIMARY KEY, scenario_id INTEGER NOT NULL, student_name TEXT NOT NULL, status TEXT NOT NULL, due_date TEXT);
           CREATE TABLE attempts (id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, last_activity TEXT, elapsed TEXT, ssh_host TEXT, ssh_port INTEGER, validation_status TEXT);
           CREATE TABLE progress_events (id INTEGER PRIMARY KEY, attempt_id INTEGER NOT NULL, event_type TEXT NOT NULL, label TEXT NOT NULL, description TEXT NOT NULL, timestamp TEXT NOT NULL);
           INSERT INTO scenarios VALUES (1,'DNS Resolution Failure','Beginner','x','dns_client_misconfiguration');
           INSERT INTO assignments VALUES (1,1,'Demo Student','ready','Sprint 2 Demo');
           INSERT INTO attempts (id, assignment_id, status, progress, ssh_host, ssh_port) VALUES (1,1,'in-progress',68,'192.168.4.105',22001);"""
    )
    old.commit(); old.close()
    init_db()
    with TestClient(backend_app) as client:
        row = client.get("/api/instructor/dashboard").json()["attempts"][0]
    assert row["student"] == "Demo Student" and row["labState"] == "not_created"


def test_backend_never_touches_docker():
    """Docker access belongs to the Scenario Manager only."""
    for path in (ROOT / "app").glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(n.split(".")[0] in ("docker", "subprocess") for n in names), f"{path.name} imports {names}"
        assert "docker.sock" not in path.read_text()


def test_cors_origins_keep_localhost_and_add_env_origins(monkeypatch):
    from app.main import cors_origins
    monkeypatch.delenv("DNE_CORS_ORIGINS", raising=False)
    assert "http://localhost:5173" in cors_origins()
    assert "http://192.168.4.105:5173" not in cors_origins()
    monkeypatch.setenv("DNE_CORS_ORIGINS", " http://192.168.4.105:5173, http://192.168.4.105:8080/ ,")
    origins = cors_origins()
    assert "http://localhost:8080" in origins
    assert "http://192.168.4.105:5173" in origins
    assert "http://192.168.4.105:8080" in origins

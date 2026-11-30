"""Scenario Manager: single-lab rules, reset-to-broken, errors, auth, persistence."""
from fastapi.testclient import TestClient

from scenario_manager.api import create_app
from scenario_manager.config import Config
from scenario_manager.runner import FakeRunner


def make(tmp_path, **kw):
    cfg = Config(runner="fake", ssh_host="lab.example", ssh_port=22001, state_file=tmp_path / "state.json", **kw)
    runner = FakeRunner()
    return TestClient(create_app(cfg, runner)), runner, cfg


def test_launch_returns_ssh_info_from_config(tmp_path):
    client, runner, _ = make(tmp_path)
    r = client.post("/labs/1/launch")
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "running"
    assert body["ssh"] == {"host": "lab.example", "port": 22001, "user": "student", "password": "student"}
    assert runner.running and runner.dns_server == "10.10.2.99"


def test_only_one_lab_at_a_time(tmp_path):
    client, _, _ = make(tmp_path)
    client.post("/labs/1/launch")
    busy = client.post("/labs/2/launch")
    assert busy.status_code == 409
    assert busy.json()["error"] == "lab_busy" and busy.json()["busy_attempt_id"] == 1
    again = client.post("/labs/1/launch")          # same attempt: harmless
    assert again.status_code == 200 and again.json()["state"] == "running"
    assert client.get("/labs/2/status").json()["lab_busy"] is True


def test_validate_and_reset_need_a_lab(tmp_path):
    client, _, _ = make(tmp_path)
    for path in ("validate", "reset", "stop"):
        r = client.post(f"/labs/1/{path}")
        assert r.status_code == 404 and r.json()["error"] == "no_lab"
    client.post("/labs/1/launch")
    assert client.post("/labs/2/validate").status_code == 404   # not the owner


def test_reset_returns_to_broken_not_fixed(tmp_path):
    client, runner, _ = make(tmp_path)
    client.post("/labs/1/launch")
    assert client.post("/labs/1/validate").json()["status"] == "fail"
    runner.student_fix()
    assert client.post("/labs/1/validate").json()["status"] == "pass"
    assert client.post("/labs/1/reset").status_code == 200
    after = client.post("/labs/1/validate").json()
    assert after["status"] == "fail" and after["error"] == "dns_server_misconfigured"


def test_stop_frees_the_slot(tmp_path):
    client, runner, _ = make(tmp_path)
    client.post("/labs/1/launch")
    assert client.post("/labs/1/stop").json()["state"] == "stopped"
    assert not runner.running
    assert client.post("/labs/2/launch").status_code == 200


def test_runner_failure_is_reported_and_recoverable(tmp_path):
    client, runner, _ = make(tmp_path)
    runner.fail_next = "docker compose up failed"
    r = client.post("/labs/1/launch")
    assert r.status_code == 502 and r.json()["error"] == "runner_error"
    assert client.get("/labs/1/status").json()["state"] == "failed"
    assert client.post("/labs/2/launch").status_code == 200   # a failed lab does not hold the slot


def test_token_required_when_configured(tmp_path):
    client, _, _ = make(tmp_path, token="s3cret")
    assert client.get("/health").status_code == 200
    assert client.post("/labs/1/launch").status_code == 401
    ok = client.post("/labs/1/launch", headers={"X-Manager-Token": "s3cret"})
    assert ok.status_code == 200


def test_state_survives_restart_and_reconciles(tmp_path):
    client, _, cfg = make(tmp_path)
    client.post("/labs/7/launch")
    # New process: the fake runner has nothing running, so the old "running" lab is stopped, not lost.
    restarted = TestClient(create_app(cfg, FakeRunner()))
    assert restarted.get("/labs/7/status").json()["state"] == "stopped"
    assert restarted.post("/labs/8/launch").status_code == 200

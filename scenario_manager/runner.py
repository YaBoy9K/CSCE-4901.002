"""Runners do the actual lab work. Only this module runs docker commands.

Owner: Zion Welsh (branch zion/scenario-manager).
DockerRunner wraps the existing compose file and the fault / validation shell
scripts. FakeRunner mimics the same behaviour in memory so the rest of the
system can be tested on machines without Docker.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from .config import Config

BROKEN_DNS = "10.10.2.99"
GOOD_DNS = "10.10.2.53"
EXPECTED_IP = "10.10.2.80"


class RunnerError(Exception):
    """A lab operation failed (docker error, timeout, unreadable validator output)."""


class FakeRunner:
    """In-memory stand-in for the Docker lab. Same results as the real validator."""

    def __init__(self):
        self.running = False
        self.dns_server = BROKEN_DNS
        self.fail_next: str | None = None   # tests set this to force an error

    def _maybe_fail(self):
        if self.fail_next:
            message, self.fail_next = self.fail_next, None
            raise RunnerError(message)

    def launch(self):
        self._maybe_fail()
        self.running = True
        self.dns_server = BROKEN_DNS

    def reset_to_broken(self):
        self._maybe_fail()
        self.dns_server = BROKEN_DNS

    def validate(self) -> dict:
        self._maybe_fail()
        if self.dns_server != GOOD_DNS:
            return {"status": "fail", "error": "dns_server_misconfigured", "dns_server": self.dns_server,
                    "expected_dns": GOOD_DNS, "resolved_ip": None, "expected_ip": EXPECTED_IP}
        return {"status": "pass", "error": None, "dns_server": self.dns_server,
                "expected_dns": GOOD_DNS, "resolved_ip": EXPECTED_IP, "expected_ip": EXPECTED_IP}

    def stop(self):
        self._maybe_fail()
        self.running = False

    def is_running(self) -> bool:
        return self.running

    # Test / demo helper: plays the student fixing resolv.conf over SSH.
    def student_fix(self):
        self.dns_server = GOOD_DNS


class DockerRunner:
    """Drives labs/dns-resolution with docker compose and the existing scripts."""

    CLIENT = "dne-client"

    def __init__(self, config: Config):
        self.config = config
        self.lab_dir = Path(config.lab_dir)
        self.runtime_dir = self.lab_dir / ".runtime"
        self.resolv_file = self.runtime_dir / "resolv.conf"

    def _env(self) -> dict:
        import os
        env = os.environ.copy()
        env["DNE_RESOLV_FILE"] = str(self.resolv_file)
        return env

    def _run(self, args: list[str], timeout: int = 180, check: bool = True) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(args, cwd=self.lab_dir, env=self._env(), capture_output=True,
                                  text=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise RunnerError(f"command not found: {args[0]}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RunnerError(f"timed out: {' '.join(args)}") from exc
        if check and proc.returncode != 0:
            raise RunnerError(f"{' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()[-400:]}")
        return proc

    def _write_resolv(self, dns_server: str):
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.resolv_file.write_text(f"nameserver {dns_server}\n")

    def launch(self):
        # The fault is in place before the client container first starts.
        self._write_resolv(BROKEN_DNS)
        self._run(["docker", "compose", "up", "-d", "--build", "--force-recreate"], timeout=600)
        self._wait_for_ssh()

    def reset_to_broken(self):
        # inject-dns-fault.sh rewrites the runtime resolv.conf and recreates the client.
        self._run(["sh", "faults/inject-dns-fault.sh"])
        self._wait_for_ssh()

    def validate(self) -> dict:
        proc = self._run(["sh", "validation/check-dns-repair.sh"], timeout=60, check=False)
        # The script exits 1 on FAIL but still prints JSON, so read the JSON, not the exit code.
        for line in reversed(proc.stdout.strip().splitlines()):
            try:
                result = json.loads(line)
            except ValueError:
                continue
            if isinstance(result, dict) and result.get("status") in ("pass", "fail"):
                return result
        raise RunnerError(f"validator gave no usable result: {(proc.stderr or proc.stdout).strip()[-300:]}")

    def stop(self):
        self._run(["docker", "compose", "down"], timeout=120)

    def is_running(self) -> bool:
        proc = self._run(["docker", "inspect", "-f", "{{.State.Running}}", self.CLIENT], timeout=15, check=False)
        return proc.returncode == 0 and proc.stdout.strip() == "true"

    def _wait_for_ssh(self):
        deadline = time.time() + self.config.ssh_ready_timeout
        while time.time() < deadline:
            proc = self._run(["docker", "exec", self.CLIENT, "pidof", "sshd"], timeout=15, check=False)
            if proc.returncode == 0:
                return
            time.sleep(1)
        raise RunnerError("lab started but sshd did not come up in time")


def make_runner(config: Config):
    if config.runner == "fake":
        return FakeRunner()
    if config.runner == "docker":
        return DockerRunner(config)
    raise ValueError(f"unknown DNE_RUNNER: {config.runner}")

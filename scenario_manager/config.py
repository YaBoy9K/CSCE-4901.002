"""Scenario Manager settings, all from environment variables.

Owner: Zion Welsh (branch zion/scenario-manager).
The SSH host students see comes from DNE_SSH_HOST, never from code.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    runner: str = "docker"          # "docker" or "fake" (no Docker; for tests and demos)
    ssh_host: str = "localhost"     # DNE_SSH_HOST: address students use to reach the lab
    ssh_port: int = 22001           # DNE_SSH_PORT: host port published by compose.yaml
    ssh_user: str = "student"
    ssh_password: str = "student"   # Sprint 3 demo only; intentionally temporary
    token: str = ""                 # DNE_MANAGER_TOKEN: shared secret with the backend
    lab_dir: Path = REPO_ROOT / "labs" / "dns-resolution"
    state_file: Path = REPO_ROOT / "labs" / "dns-resolution" / ".runtime" / "manager-state.json"
    ssh_ready_timeout: int = 40     # seconds to wait for sshd after launch

    @classmethod
    def from_env(cls, env=None) -> "Config":
        env = os.environ if env is None else env
        lab_dir = Path(env.get("DNE_LAB_DIR", str(cls.lab_dir)))
        return cls(
            runner=env.get("DNE_RUNNER", cls.runner).lower(),
            ssh_host=env.get("DNE_SSH_HOST", cls.ssh_host),
            ssh_port=int(env.get("DNE_SSH_PORT", cls.ssh_port)),
            ssh_user=env.get("DNE_SSH_USER", cls.ssh_user),
            ssh_password=env.get("DNE_SSH_PASSWORD", cls.ssh_password),
            token=env.get("DNE_MANAGER_TOKEN", ""),
            lab_dir=lab_dir,
            state_file=Path(env.get("DNE_MANAGER_STATE", str(lab_dir / ".runtime" / "manager-state.json"))),
            ssh_ready_timeout=int(env.get("DNE_SSH_READY_TIMEOUT", cls.ssh_ready_timeout)),
        )

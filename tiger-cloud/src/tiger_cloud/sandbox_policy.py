"""Fail-closed policy for disposable untrusted deployment build sandboxes.

This validates the security contract only. It does not launch containers or claim
that a host has gVisor/Kata installed. A future executor must prove runtime
availability and enforce this policy through a dedicated sandbox manager.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SandboxPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    runtime: Literal["runsc", "kata"] = "runsc"
    image: str = Field(min_length=1, max_length=512)
    uid: int = Field(default=10001, ge=1, le=2**31 - 1)
    memory_mb: int = Field(default=2048, ge=256, le=65536)
    cpu_millis: int = Field(default=2000, ge=100, le=64000)
    pids_limit: int = Field(default=128, ge=16, le=4096)
    disk_mb: int = Field(default=4096, ge=128, le=1048576)
    timeout_seconds: int = Field(default=900, ge=10, le=86400)
    network: Literal["none"] = "none"
    read_only_root: Literal[True] = True
    no_new_privileges: Literal[True] = True
    drop_all_capabilities: Literal[True] = True
    seccomp_profile: Literal["runtime-default"] = "runtime-default"
    ephemeral_workspace: Literal[True] = True
    host_mounts: tuple[str, ...] = ()
    environment: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def enforce_isolation_contract(self):
        if "@sha256:" not in self.image:
            raise ValueError("sandbox image must be pinned by immutable sha256 digest")
        digest = self.image.rsplit("@sha256:", 1)[-1]
        if len(digest) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in digest):
            raise ValueError("sandbox image digest must be 64 hexadecimal characters")
        if self.host_mounts:
            raise ValueError("host mounts are forbidden for untrusted builds")
        forbidden = {"DOCKER_HOST", "CONTAINER_HOST", "KUBECONFIG"}
        if forbidden.intersection(self.environment):
            raise ValueError("host container-control environment variables are forbidden")
        return self

    def runtime_requirements(self) -> dict:
        """Return an auditable, provider-neutral enforcement checklist."""
        return {
            "runtime": self.runtime,
            "image": self.image,
            "uid": self.uid,
            "memory_bytes": self.memory_mb * 1024 * 1024,
            "cpu_millis": self.cpu_millis,
            "pids_limit": self.pids_limit,
            "disk_bytes": self.disk_mb * 1024 * 1024,
            "timeout_seconds": self.timeout_seconds,
            "network": "none",
            "read_only_root": True,
            "no_new_privileges": True,
            "drop_all_capabilities": True,
            "seccomp_profile": "runtime-default",
            "ephemeral_workspace": True,
            "host_mounts": [],
        }

"""Measured host capacity contracts and fail-closed placement scheduler.

This module deliberately does not provision hardware. It decides whether a
registered machine has enough measured headroom for a model workload.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GPUDevice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)
    vram_total_mb: int = Field(ge=1)
    vram_free_mb: int = Field(ge=0)

    @field_validator("vram_free_mb")
    @classmethod
    def free_must_not_exceed_total(cls, value: int, info):
        total = info.data.get("vram_total_mb")
        if total is not None and value > total:
            raise ValueError("GPU free VRAM cannot exceed total VRAM")
        return value


class HostCapacityReport(BaseModel):
    """Hardware facts reported by a host agent; all capacities are measured."""

    model_config = ConfigDict(extra="forbid")
    node_id: str = Field(min_length=3, max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]+$")
    observed_at: datetime
    cpu_count: int = Field(ge=1, le=4096)
    ram_total_mb: int = Field(ge=1)
    ram_available_mb: int = Field(ge=0)
    disk_total_gb: float = Field(gt=0)
    disk_free_gb: float = Field(ge=0)
    gpus: list[GPUDevice] = Field(default_factory=list, max_length=16)
    gpu_runtime: Literal["cuda", "rocm", "metal", "none", "unknown"] = "unknown"
    driver_version: str | None = Field(default=None, max_length=128)
    runtime_ready: bool = False

    @field_validator("observed_at")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")
        return value

    @field_validator("ram_available_mb")
    @classmethod
    def ram_available_must_not_exceed_total(cls, value: int, info):
        total = info.data.get("ram_total_mb")
        if total is not None and value > total:
            raise ValueError("available RAM cannot exceed total RAM")
        return value

    @field_validator("disk_free_gb")
    @classmethod
    def disk_free_must_not_exceed_total(cls, value: float, info):
        total = info.data.get("disk_total_gb")
        if total is not None and value > total:
            raise ValueError("free disk cannot exceed total disk")
        return value


class ModelPlacementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str = Field(min_length=1, max_length=128)
    required_ram_mb: int = Field(ge=1)
    required_vram_mb: int = Field(default=0, ge=0)
    required_cpu_count: int = Field(default=2, ge=1, le=4096)
    required_disk_gb: float = Field(default=1, gt=0)
    require_gpu: bool = False


class PlacementDecision(BaseModel):
    accepted: bool
    node_id: str | None = None
    expires_at: datetime | None = None
    reasons: list[str] = Field(default_factory=list)
    reserved_ram_mb: int = 0
    reserved_vram_mb: int = 0
    reserved_cpu_count: int = 0
    reserved_disk_gb: float = 0


class _Reservation(BaseModel):
    request: ModelPlacementRequest
    tenant_id: str


class HostCapacityScheduler:
    """Thread-safe in-process reservation ledger; durable distributed locking is a later gate."""

    def __init__(self, *, heartbeat_ttl_seconds: int = 90, ram_safety_margin: float = 0.15):
        if heartbeat_ttl_seconds < 1 or not 0 <= ram_safety_margin < 1:
            raise ValueError("invalid scheduler safety settings")
        self.heartbeat_ttl = timedelta(seconds=heartbeat_ttl_seconds)
        self.ram_safety_margin = ram_safety_margin
        self._nodes: dict[str, HostCapacityReport] = {}
        self._reservations: dict[str, dict[str, _Reservation]] = {}
        self._lock = RLock()

    def report(self, report: HostCapacityReport) -> None:
        with self._lock:
            self._nodes[report.node_id] = report
            self._reservations.setdefault(report.node_id, {})

    def remove(self, node_id: str) -> None:
        with self._lock:
            self._nodes.pop(node_id, None)
            self._reservations.pop(node_id, None)

    def place(
        self,
        request: ModelPlacementRequest,
        *,
        tenant_id: str,
        now: datetime | None = None,
    ) -> PlacementDecision:
        instant = now or datetime.now(timezone.utc)
        with self._lock:
            candidates: list[tuple[float, str, int, int, int, float]] = []
            rejected: list[str] = []
            for node_id, node in self._nodes.items():
                age = instant - node.observed_at.astimezone(timezone.utc)
                if age < timedelta(seconds=-30) or age > self.heartbeat_ttl:
                    rejected.append(f"{node_id}: hardware heartbeat is stale or from the future")
                    continue
                if not node.runtime_ready:
                    rejected.append(f"{node_id}: model runtime is not ready")
                    continue
                if request.require_gpu and not node.gpus:
                    rejected.append(f"{node_id}: GPU required but not detected")
                    continue
                if request.required_vram_mb and not node.gpus:
                    rejected.append(f"{node_id}: requested VRAM but no GPU is detected")
                    continue

                reservations = self._reservations[node_id].values()
                used_ram = sum(item.request.required_ram_mb for item in reservations)
                used_vram = sum(item.request.required_vram_mb for item in reservations)
                used_cpu = sum(item.request.required_cpu_count for item in reservations)
                used_disk = sum(item.request.required_disk_gb for item in reservations)
                safe_ram = int(node.ram_available_mb * (1 - self.ram_safety_margin))
                free_vram = max((gpu.vram_free_mb for gpu in node.gpus), default=0)
                remaining = (
                    safe_ram - used_ram - request.required_ram_mb,
                    free_vram - used_vram - request.required_vram_mb,
                    node.cpu_count - used_cpu - request.required_cpu_count,
                    node.disk_free_gb - used_disk - request.required_disk_gb,
                )
                if remaining[0] < 0:
                    rejected.append(f"{node_id}: insufficient safe RAM headroom")
                    continue
                if remaining[1] < 0:
                    rejected.append(f"{node_id}: insufficient free GPU VRAM")
                    continue
                if remaining[2] < 0:
                    rejected.append(f"{node_id}: insufficient CPU capacity")
                    continue
                if remaining[3] < 0:
                    rejected.append(f"{node_id}: insufficient persistent disk capacity")
                    continue
                # Prefer the smallest node that fits, preserving larger nodes for larger models.
                score = safe_ram + free_vram + node.cpu_count * 1024 + node.disk_free_gb * 1024
                candidates.append((score, node_id, request.required_ram_mb,
                                   request.required_vram_mb, request.required_cpu_count,
                                   request.required_disk_gb))

            if not candidates:
                return PlacementDecision(accepted=False, reasons=rejected or ["no healthy model host is registered"])
            _, selected, ram, vram, cpu, disk = min(candidates, key=lambda item: (item[0], item[1]))
            self._reservations[selected][f"{tenant_id}:{request.model_id}"] = _Reservation(
                request=request, tenant_id=tenant_id
            )
            return PlacementDecision(
                accepted=True, node_id=selected, reasons=[],
                reserved_ram_mb=ram, reserved_vram_mb=vram,
                reserved_cpu_count=cpu, reserved_disk_gb=disk,
            )

    def release(self, node_id: str, model_id: str, *, tenant_id: str) -> bool:
        key = f"{tenant_id}:{model_id}"
        with self._lock:
            reservations = self._reservations.get(node_id)
            if reservations is None:
                return False
            reservation = reservations.get(key)
            if reservation is None or reservation.tenant_id != tenant_id:
                return False
            del reservations[key]
            return True

"""Deterministic, fail-closed resource placement primitives for TIGER CLOUD.

This module is deliberately provider-neutral. It computes a placement from a
fresh node inventory and explicit resource requirements; durable reservations
and a distributed scheduler are separate acceptance gates.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable


@dataclass(frozen=True)
class ResourceRequest:
    cpu_cores: int = 0
    memory_mb: int = 0
    gpu_count: int = 0
    gpu_memory_mb: int = 0

    def __post_init__(self) -> None:
        if any(value < 0 for value in (
            self.cpu_cores, self.memory_mb, self.gpu_count, self.gpu_memory_mb
        )):
            raise ValueError("resource requests must be non-negative")
        if self.gpu_count == 0 and self.gpu_memory_mb:
            raise ValueError("GPU memory cannot be requested without a GPU")


@dataclass(frozen=True)
class NodeCapacity:
    node_id: str
    cpu_cores: int
    memory_mb: int
    gpu_count: int
    gpu_memory_mb: int
    status: str = "online"
    last_heartbeat: datetime | None = None
    reserved_cpu_cores: int = 0
    reserved_memory_mb: int = 0
    reserved_gpu_count: int = 0
    reserved_gpu_memory_mb: int = 0


@dataclass(frozen=True)
class Placement:
    node_id: str
    remaining_cpu_cores: int
    remaining_memory_mb: int
    remaining_gpu_count: int
    remaining_gpu_memory_mb: int


def select_node(
    nodes: Iterable[NodeCapacity],
    request: ResourceRequest,
    *,
    now: datetime | None = None,
    stale_after_seconds: int = 90,
) -> Placement | None:
    """Choose the tightest fitting fresh online node; ties break by node ID."""
    if stale_after_seconds < 1:
        raise ValueError("stale_after_seconds must be positive")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    candidates: list[tuple[tuple[int, int, int, int, str], Placement]] = []
    for node in nodes:
        if node.status != "online" or not node.node_id:
            continue
        if node.last_heartbeat is None:
            continue
        heartbeat = node.last_heartbeat
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=timezone.utc)
        if now - heartbeat > timedelta(seconds=stale_after_seconds):
            continue
        remaining = (
            node.cpu_cores - node.reserved_cpu_cores,
            node.memory_mb - node.reserved_memory_mb,
            node.gpu_count - node.reserved_gpu_count,
            node.gpu_memory_mb - node.reserved_gpu_memory_mb,
        )
        if any(value < 0 for value in remaining):
            continue
        if (remaining[0] < request.cpu_cores or remaining[1] < request.memory_mb
            or remaining[2] < request.gpu_count or remaining[3] < request.gpu_memory_mb):
            continue
        # Best-fit score reduces fragmentation; deterministic node ID tie-break.
        score = (
            remaining[0] - request.cpu_cores,
            remaining[1] - request.memory_mb,
            remaining[2] - request.gpu_count,
            remaining[3] - request.gpu_memory_mb,
            node.node_id,
        )
        candidates.append((score, Placement(node.node_id, *remaining)))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None

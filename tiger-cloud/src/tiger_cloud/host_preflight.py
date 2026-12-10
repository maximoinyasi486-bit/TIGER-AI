"""Read-only preflight for a proposed TIGER CLOUD model-host node.

This command never installs packages, starts services, or changes host settings.
It reports usable memory, persistent-disk headroom, CPU count and optional NVIDIA
GPU visibility so an operator can size a model from measured resources.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _mem_available_mb(proc_meminfo: Path = Path("/proc/meminfo")) -> int | None:
    try:
        for line in proc_meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _cgroup_memory_limit_mb(
    v2_limit: Path = Path("/sys/fs/cgroup/memory.max"),
    v1_limit: Path = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
) -> int | None:
    for path in (v2_limit, v1_limit):
        try:
            raw = path.read_text(encoding="ascii").strip()
            if raw == "max":
                continue
            value = int(raw)
            # cgroup v1 uses a huge sentinel for "unlimited".
            if value > 1 << 60:
                continue
            if value > 0:
                return value // (1024 * 1024)
        except (OSError, ValueError):
            continue
    return None


def _gpu_inventory() -> list[dict[str, Any]]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return []
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    devices = []
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(",", 1)]
        if len(parts) == 2:
            try:
                devices.append({"name": parts[0], "vram_mb": int(parts[1])})
            except ValueError:
                continue
    return devices


def collect_host_facts(
    *,
    meminfo: Path = Path("/proc/meminfo"),
    cgroup_v2: Path = Path("/sys/fs/cgroup/memory.max"),
    cgroup_v1: Path = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    disk_path: str = "/var/lib/tiger-cloud/models",
    gpu_inventory: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    available = _mem_available_mb(meminfo)
    cgroup_limit = _cgroup_memory_limit_mb(cgroup_v2, cgroup_v1)
    disk_target = Path(disk_path)
    while not disk_target.exists() and disk_target != disk_target.parent:
        disk_target = disk_target.parent
    try:
        disk = shutil.disk_usage(disk_target)
        disk_free_gb = round(disk.free / (1024 ** 3), 2)
    except OSError:
        disk_free_gb = None
    return {
        "ram_available_mb": available,
        "cgroup_memory_limit_mb": cgroup_limit,
        "cpu_count": os.cpu_count(),
        "model_disk_path": disk_path,
        "model_disk_free_gb": disk_free_gb,
        "gpus": _gpu_inventory() if gpu_inventory is None else gpu_inventory,
    }


def evaluate_host_facts(
    facts: dict[str, Any],
    *,
    min_ram_mb: int,
    min_disk_gb: float,
    require_gpu: bool = False,
) -> list[str]:
    errors: list[str] = []
    available = facts.get("ram_available_mb")
    limit = facts.get("cgroup_memory_limit_mb")
    effective_ram = min(value for value in (available, limit) if isinstance(value, int)) if any(
        isinstance(value, int) for value in (available, limit)
    ) else None
    if effective_ram is None:
        errors.append("could not measure available RAM or container memory limit")
    elif effective_ram < min_ram_mb:
        errors.append(f"available RAM budget {effective_ram} MB is below required {min_ram_mb} MB")
    disk = facts.get("model_disk_free_gb")
    if not isinstance(disk, (int, float)):
        errors.append("could not measure free model-disk capacity")
    elif disk < min_disk_gb:
        errors.append(f"free model disk {disk} GB is below required {min_disk_gb} GB")
    if require_gpu and not facts.get("gpus"):
        errors.append("a supported NVIDIA GPU was required but none was detected")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-ram-mb", type=int, required=True)
    parser.add_argument("--min-disk-gb", type=float, required=True)
    parser.add_argument("--disk-path", default="/var/lib/tiger-cloud/models")
    parser.add_argument("--require-gpu", action="store_true")
    args = parser.parse_args()
    if args.min_ram_mb < 1 or args.min_disk_gb <= 0:
        parser.error("minimum RAM and disk requirements must be positive")
    facts = collect_host_facts(disk_path=args.disk_path)
    errors = evaluate_host_facts(
        facts, min_ram_mb=args.min_ram_mb,
        min_disk_gb=args.min_disk_gb, require_gpu=args.require_gpu,
    )
    print(json.dumps({"facts": facts, "ready": not errors, "blockers": errors}, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

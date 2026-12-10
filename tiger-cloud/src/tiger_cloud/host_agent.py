"""Read-only Linux model-host telemetry collector.

The agent only reports measured capacity. It does not install drivers, alter
firewall rules, download models, or start privileged services.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from tiger_cloud.host_capacity import GPUDevice, HostCapacityReport


def _memory_mb() -> tuple[int, int]:
    values: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        key, _, remainder = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            values[key] = int(remainder.strip().split()[0]) // 1024
    if "MemTotal" not in values or "MemAvailable" not in values:
        raise RuntimeError("Linux memory measurements are incomplete")
    return values["MemTotal"], values["MemAvailable"]


def _gpus() -> tuple[list[GPUDevice], str, str | None]:
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.free",
             "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True, timeout=5,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return [], "none", None

    devices: list[GPUDevice] = []
    for line in result.stdout.splitlines():
        fields = [part.strip() for part in line.split(",", 2)]
        if len(fields) != 3:
            raise RuntimeError("nvidia-smi returned an invalid GPU measurement")
        devices.append(GPUDevice(
            name=fields[0], vram_total_mb=int(fields[1]), vram_free_mb=int(fields[2])
        ))
    if not devices:
        return [], "none", None
    driver = None
    try:
        driver_result = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
            check=True, capture_output=True, text=True, timeout=5,
        )
        driver = driver_result.stdout.splitlines()[0].strip() or None
    except (IndexError, FileNotFoundError, subprocess.SubprocessError):
        pass
    return devices, "cuda", driver


def collect_host_report(node_id: str, model_storage_path: str) -> HostCapacityReport:
    """Collect bounded, read-only measurements from the current Linux host."""
    if os.name != "posix" or not Path("/proc/meminfo").exists():
        raise RuntimeError("the TIGER CLOUD host agent currently requires Linux")
    storage = Path(model_storage_path).expanduser()
    existing = storage
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    if not existing.is_dir():
        raise RuntimeError("model storage path has no existing directory ancestor")

    ram_total, ram_available = _memory_mb()
    disk = shutil.disk_usage(existing)
    gpus, gpu_runtime, driver = _gpus()
    return HostCapacityReport(
        node_id=node_id,
        observed_at=datetime.now(timezone.utc),
        cpu_count=os.cpu_count() or 1,
        ram_total_mb=ram_total,
        ram_available_mb=ram_available,
        disk_total_gb=round(disk.total / 1024**3, 2),
        disk_free_gb=round(disk.free / 1024**3, 2),
        gpus=gpus,
        gpu_runtime=gpu_runtime,
        driver_version=driver,
        # Runtime readiness must be proven by a separate authenticated probe.
        runtime_ready=False,
    )


def main() -> None:
    node_id = os.environ.get("TIGER_CLOUD_NODE_ID", "")
    storage = os.environ.get("TIGER_CLOUD_MODEL_STORAGE", "/var/lib/tiger-cloud/models")
    if not node_id:
        raise SystemExit("TIGER_CLOUD_NODE_ID is required")
    report = collect_host_report(node_id, storage)
    print(json.dumps(report.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()

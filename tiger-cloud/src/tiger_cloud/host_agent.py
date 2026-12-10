"""Read-only Linux model-host telemetry collector.

The agent only reports measured capacity. It does not install drivers, alter
firewall rules, download models, or start privileged services.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from tiger_cloud.host_capacity import GPUDevice, HostCapacityReport


def _memory_mb(
    meminfo_path: Path = Path("/proc/meminfo"),
    cgroup_root: Path = Path("/sys/fs/cgroup"),
) -> tuple[int, int]:
    """Return effective RAM capacity, respecting container cgroup limits."""
    values: dict[str, int] = {}
    for line in meminfo_path.read_text(encoding="ascii").splitlines():
        key, _, remainder = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            values[key] = int(remainder.strip().split()[0]) // 1024
    if "MemTotal" not in values or "MemAvailable" not in values:
        raise RuntimeError("Linux memory measurements are incomplete")

    host_total, host_available = values["MemTotal"], values["MemAvailable"]
    candidates = [
        (cgroup_root / "memory.max", cgroup_root / "memory.current", True),
        (cgroup_root / "memory" / "memory.limit_in_bytes", cgroup_root / "memory" / "memory.usage_in_bytes", False),
    ]
    for limit_path, usage_path, v2 in candidates:
        try:
            raw_limit = limit_path.read_text(encoding="ascii").strip()
            raw_usage = usage_path.read_text(encoding="ascii").strip()
            if v2 and raw_limit == "max":
                continue
            limit_bytes, usage_bytes = int(raw_limit), int(raw_usage)
            # cgroup v1 commonly represents unlimited memory with a huge sentinel.
            if limit_bytes <= 0 or limit_bytes >= (1 << 60):
                continue
            effective_total = min(host_total, limit_bytes // 1024**2)
            effective_available = min(host_available, max(0, limit_bytes - usage_bytes) // 1024**2)
            if effective_total < 1:
                raise RuntimeError("container memory limit is below one MiB")
            return effective_total, min(effective_total, effective_available)
        except FileNotFoundError:
            continue
        except (ValueError, OSError) as exc:
            raise RuntimeError("container memory measurements are invalid") from exc
    return host_total, host_available


def _cpu_count(cgroup_root: Path = Path("/sys/fs/cgroup"), host_count: int | None = None) -> int:
    """Return a conservative CPU count bounded by cgroup quota and cpuset."""
    effective = max(1, host_count if host_count is not None else (os.cpu_count() or 1))
    cpuset_candidates = [cgroup_root / "cpuset.cpus.effective", cgroup_root / "cpuset" / "cpuset.cpus"]
    for path in cpuset_candidates:
        try:
            raw = path.read_text(encoding="ascii").strip()
            if raw:
                allowed = 0
                for part in raw.split(","):
                    bounds = part.split("-", 1)
                    start = int(bounds[0])
                    end = int(bounds[-1])
                    if start < 0 or end < start:
                        raise ValueError("invalid CPU set range")
                    allowed += end - start + 1
                effective = min(effective, max(1, allowed))
                break
        except FileNotFoundError:
            continue
        except (ValueError, OSError) as exc:
            raise RuntimeError("container CPU-set measurement is invalid") from exc

    quota_candidates = [
        (cgroup_root / "cpu.max", None, True),
        (cgroup_root / "cpu" / "cpu.cfs_quota_us", cgroup_root / "cpu" / "cpu.cfs_period_us", False),
    ]
    for quota_path, period_path, v2 in quota_candidates:
        try:
            if v2:
                quota_raw, period_raw = quota_path.read_text(encoding="ascii").split()
                if quota_raw == "max":
                    continue
                quota, period = int(quota_raw), int(period_raw)
            else:
                quota, period = int(quota_path.read_text(encoding="ascii").strip()), int(period_path.read_text(encoding="ascii").strip())
                if quota < 0:
                    continue
            if quota <= 0 or period <= 0:
                raise ValueError("invalid CPU quota")
            effective = min(effective, max(1, quota // period))
            break
        except FileNotFoundError:
            continue
        except (ValueError, OSError) as exc:
            raise RuntimeError("container CPU quota measurement is invalid") from exc
    return effective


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


def _runtime_is_ready(runtime_url: str | None) -> bool:
    if not runtime_url:
        return False
    url = runtime_url.rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def collect_host_report(
    node_id: str, model_storage_path: str, *, runtime_url: str | None = None,
) -> HostCapacityReport:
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
        cpu_count=_cpu_count(),
        ram_total_mb=ram_total,
        ram_available_mb=ram_available,
        disk_total_gb=round(disk.total / 1024**3, 2),
        disk_free_gb=round(disk.free / 1024**3, 2),
        gpus=gpus,
        gpu_runtime=gpu_runtime,
        driver_version=driver,
        # Only mark ready after a live Ollama API health probe succeeds.
        runtime_ready=_runtime_is_ready(runtime_url),
    )


def post_heartbeat(
    report: HostCapacityReport, *, api_url: str, tenant_token: str, host_token: str,
) -> None:
    """Send one measured heartbeat using tenant and per-host credentials."""
    if not api_url.startswith("https://") and not api_url.startswith("http://api:"):
        raise ValueError("API URL must use HTTPS or the private Compose api service")
    request = urllib.request.Request(
        api_url.rstrip("/") + "/api/v1/model-hosts/heartbeat",
        data=json.dumps(report.model_dump(mode="json")).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + tenant_token,
            "X-Tiger-Host-Token": host_token,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 200:
            raise RuntimeError(f"heartbeat rejected with HTTP {response.status}")
        payload = json.loads(response.read().decode("utf-8"))
        if payload.get("accepted") is not True:
            raise RuntimeError("control plane did not accept the host heartbeat")


def main() -> None:
    node_id = os.environ.get("TIGER_CLOUD_NODE_ID", "")
    storage = os.environ.get("TIGER_CLOUD_MODEL_STORAGE", "/var/lib/tiger-cloud/models")
    api_url = os.environ.get("TIGER_CLOUD_API_URL", "http://api:8001")
    runtime_url = os.environ.get("TIGER_CLOUD_OLLAMA_URL", "http://model-runtime:11434")
    tenant_token = os.environ.get("TIGER_CLOUD_TENANT_TOKEN", "")
    host_token = os.environ.get("TIGER_CLOUD_HOST_TOKEN", "")
    interval = int(os.environ.get("TIGER_CLOUD_HEARTBEAT_INTERVAL_SECONDS", "30"))
    if not node_id or not tenant_token or not host_token:
        raise SystemExit("TIGER_CLOUD_NODE_ID, TIGER_CLOUD_TENANT_TOKEN and TIGER_CLOUD_HOST_TOKEN are required")
    if interval < 10 or interval > 300:
        raise SystemExit("TIGER_CLOUD_HEARTBEAT_INTERVAL_SECONDS must be between 10 and 300")
    while True:
        try:
            report = collect_host_report(node_id, storage, runtime_url=runtime_url)
            post_heartbeat(report, api_url=api_url, tenant_token=tenant_token, host_token=host_token)
            print(json.dumps({"heartbeat": "accepted", "node_id": node_id,
                              "gpu_count": len(report.gpus), "runtime_ready": report.runtime_ready}), flush=True)
        except Exception as exc:
            print(json.dumps({"heartbeat": "failed", "node_id": node_id,
                              "error": str(exc)[:300]}), flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    main()

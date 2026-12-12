"""Read-only metrics from the API host; absent platform metrics stay null."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any

_PROCESS_STARTED = time.monotonic()


def _memory_bytes() -> dict[str, int] | None:
    """Read Linux memory totals without introducing a platform dependency."""
    try:
        values: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, raw = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(raw.strip().split()[0]) * 1024
        if "MemTotal" not in values or "MemAvailable" not in values:
            return None
        return {"total": values["MemTotal"], "available": values["MemAvailable"], "used": values["MemTotal"] - values["MemAvailable"]}
    except (OSError, ValueError, IndexError):
        return None


def _network_bytes() -> dict[str, int] | None:
    try:
        received = sent = 0
        rows = Path("/proc/net/dev").read_text(encoding="ascii").splitlines()[2:]
        for row in rows:
            interface, counters = row.split(":", 1)
            if interface.strip() == "lo":
                continue
            values = counters.split()
            received += int(values[0])
            sent += int(values[8])
        return {"received_total_bytes": received, "sent_total_bytes": sent, "scope": "host_since_boot"}
    except (OSError, ValueError, IndexError):
        return None


def host_metrics() -> dict[str, Any]:
    """Return host observations and explicit unavailable values, never estimates."""
    configured_path = os.getenv("TIGER_CLOUD_STORAGE_PATH", "").strip()
    data_path = Path(configured_path).expanduser() if configured_path else Path("data")
    path_scope = "configured_storage" if configured_path and data_path.exists() else "api_working_directory_fallback"
    if not data_path.exists():
        data_path = Path.cwd()
    try:
        disk = shutil.disk_usage(data_path)
        disk_metrics: dict[str, int | str] | None = {"total": disk.total, "used": disk.used, "free": disk.free, "path_scope": path_scope}
    except OSError:
        disk_metrics = None
    try:
        averages = os.getloadavg()
        load = {"1m": averages[0], "5m": averages[1], "15m": averages[2], "scope": "host_load_average"}
    except (AttributeError, OSError):
        load = None
    return {
        "observed_at": time.time(),
        "uptime_seconds": max(0, int(time.monotonic() - _PROCESS_STARTED)),
        "cpu": {"logical_processors": os.cpu_count(), "load_average": load, "utilization_percent": None, "utilization_status": "not_available"},
        "memory_bytes": _memory_bytes(),
        "gpu": {"utilization_percent": None, "status": "reported_by_registered_workers_only"},
        "disk_bytes": disk_metrics,
        "network": _network_bytes(),
    }

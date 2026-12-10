from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from tiger_cloud.host_capacity import (
    GPUDevice, HostCapacityReport, HostCapacityScheduler, ModelPlacementRequest,
)


def node(**overrides):
    values = {
        "node_id": "gpu-node-01",
        "observed_at": datetime.now(timezone.utc),
        "cpu_count": 16,
        "ram_total_mb": 65536,
        "ram_available_mb": 50000,
        "disk_total_gb": 1000,
        "disk_free_gb": 800,
        "gpus": [{"name": "NVIDIA GPU", "vram_total_mb": 24576, "vram_free_mb": 22000}],
        "gpu_runtime": "cuda",
        "driver_version": "550.1",
        "runtime_ready": True,
    }
    values.update(overrides)
    return HostCapacityReport(**values)


def request(model_id="coder-7b", **overrides):
    values = {
        "model_id": model_id,
        "required_ram_mb": 12000,
        "required_vram_mb": 10000,
        "required_cpu_count": 4,
        "required_disk_gb": 80,
        "require_gpu": True,
    }
    values.update(overrides)
    return ModelPlacementRequest(**values)


def test_capacity_report_rejects_impossible_measurements():
    with pytest.raises(ValidationError):
        node(ram_total_mb=100, ram_available_mb=200)
    with pytest.raises(ValidationError):
        GPUDevice(name="GPU", vram_total_mb=100, vram_free_mb=101)


def test_capacity_report_requires_timezone_aware_timestamp():
    with pytest.raises(ValidationError):
        node(observed_at=datetime.now())


def test_scheduler_places_on_healthy_measured_gpu_node():
    scheduler = HostCapacityScheduler()
    scheduler.report(node())
    decision = scheduler.place(request(), tenant_id="tenant-a")
    assert decision.accepted
    assert decision.node_id == "gpu-node-01"
    assert decision.reserved_vram_mb == 10000


def test_scheduler_rejects_stale_heartbeat():
    scheduler = HostCapacityScheduler(heartbeat_ttl_seconds=60)
    scheduler.report(node(observed_at=datetime.now(timezone.utc) - timedelta(minutes=5)))
    decision = scheduler.place(request(), tenant_id="tenant-a")
    assert not decision.accepted
    assert "stale" in decision.reasons[0]


def test_scheduler_rejects_future_heartbeat():
    scheduler = HostCapacityScheduler()
    scheduler.report(node(observed_at=datetime.now(timezone.utc) + timedelta(minutes=2)))
    assert not scheduler.place(request(), tenant_id="tenant-a").accepted


def test_scheduler_rejects_unready_runtime():
    scheduler = HostCapacityScheduler()
    scheduler.report(node(runtime_ready=False))
    assert "runtime is not ready" in scheduler.place(request(), tenant_id="tenant-a").reasons[0]


def test_scheduler_rejects_missing_gpu():
    scheduler = HostCapacityScheduler()
    scheduler.report(node(gpus=[], gpu_runtime="none"))
    decision = scheduler.place(request(), tenant_id="tenant-a")
    assert not decision.accepted
    assert "GPU required" in decision.reasons[0]


def test_scheduler_enforces_ram_vram_cpu_and_disk_budgets():
    scheduler = HostCapacityScheduler()
    scheduler.report(node(ram_available_mb=10000, gpus=[{
        "name": "GPU", "vram_total_mb": 12000, "vram_free_mb": 9000
    }], cpu_count=4, disk_free_gb=20))
    decision = scheduler.place(request(
        required_ram_mb=9000, required_vram_mb=8000,
        required_cpu_count=4, required_disk_gb=10,
    ), tenant_id="tenant-a")
    assert not decision.accepted
    assert any("RAM" in reason for reason in decision.reasons)


def test_scheduler_reserves_capacity_and_prevents_overcommit():
    scheduler = HostCapacityScheduler(ram_safety_margin=0)
    scheduler.report(node(ram_available_mb=16000, gpus=[{
        "name": "GPU", "vram_total_mb": 12000, "vram_free_mb": 12000
    }], cpu_count=8, disk_free_gb=200))
    first = scheduler.place(request("model-a", required_ram_mb=8000, required_vram_mb=6000), tenant_id="tenant-a")
    second = scheduler.place(request("model-b", required_ram_mb=8000, required_vram_mb=6000), tenant_id="tenant-b")
    assert first.accepted
    assert not second.accepted


def test_scheduler_release_is_tenant_scoped():
    scheduler = HostCapacityScheduler(ram_safety_margin=0)
    scheduler.report(node())
    assert scheduler.place(request("model-a"), tenant_id="tenant-a").accepted
    assert not scheduler.release("gpu-node-01", "model-a", tenant_id="tenant-b")
    assert scheduler.release("gpu-node-01", "model-a", tenant_id="tenant-a")


def test_scheduler_handles_concurrent_placement_without_overcommit():
    scheduler = HostCapacityScheduler(ram_safety_margin=0)
    scheduler.report(node(ram_available_mb=24000, gpus=[{
        "name": "GPU", "vram_total_mb": 20000, "vram_free_mb": 20000
    }], cpu_count=12, disk_free_gb=400))
    def place(i):
        return scheduler.place(request(f"model-{i}", required_ram_mb=12000,
                                       required_vram_mb=10000), tenant_id=f"tenant-{i}").accepted
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(place, range(8)))
    assert sum(results) == 2


def test_scheduler_reports_no_registered_host():
    scheduler = HostCapacityScheduler()
    decision = scheduler.place(request(), tenant_id="tenant-a")
    assert not decision.accepted
    assert decision.reasons == ["no healthy model host is registered"]

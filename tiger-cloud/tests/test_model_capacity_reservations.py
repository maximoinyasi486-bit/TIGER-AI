from datetime import datetime, timedelta, timezone

import pytest

from tiger_cloud.host_capacity import GPUDevice, HostCapacityReport, ModelPlacementRequest
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def repository(tmp_path):
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'reservations.db'}", create_schema=True)
    yield repo
    repo.close()


def enroll_ready_gpu_host(repo, tenant_id="tenant-a", node_id="gpu-node-a"):
    now = datetime.now(timezone.utc)
    repo.register_model_host(
        host_id=f"host-{tenant_id}", tenant_id=tenant_id, node_id=node_id,
        credential_hash=(tenant_id.encode().hex() + "0" * 64)[:64],
        created_at=now,
    )
    repo.activate_model_host(host_id=f"host-{tenant_id}", tenant_id=tenant_id)
    report = HostCapacityReport(
        node_id=node_id, observed_at=now, cpu_count=32,
        ram_total_mb=131072, ram_available_mb=64000,
        disk_total_gb=1000, disk_free_gb=500,
        gpus=[GPUDevice(name="test-gpu", vram_total_mb=24576, vram_free_mb=20000)],
        gpu_runtime="cuda", runtime_ready=True,
    )
    assert repo.record_model_host_heartbeat(
        tenant_id=tenant_id,
        credential_hash=(tenant_id.encode().hex() + "0" * 64)[:64],
        report=report,
    )
    return now


def request(model_id="model-a", ram=8192, vram=8000):
    return ModelPlacementRequest(
        model_id=model_id, required_ram_mb=ram, required_vram_mb=vram,
        required_cpu_count=4, required_disk_gb=30, require_gpu=True,
    )


def test_durable_reservation_and_release_are_tenant_scoped(repository):
    now = enroll_ready_gpu_host(repository)
    decision = repository.reserve_model_capacity(
        reservation_id="reservation-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
    )
    assert decision.accepted is True
    assert decision.node_id == "gpu-node-a"
    assert repository.list_model_reservations(tenant_id="tenant-a")[0]["status"] == "active"
    assert repository.list_model_reservations(tenant_id="tenant-b") == []
    assert repository.release_model_capacity(
        tenant_id="tenant-b", reservation_id="reservation-a", now=now,
    ) is False
    assert repository.release_model_capacity(
        tenant_id="tenant-a", reservation_id="reservation-a", now=now,
    ) is True
    assert repository.release_model_capacity(
        tenant_id="tenant-a", reservation_id="reservation-a", now=now,
    ) is False
    assert repository.list_model_reservations(tenant_id="tenant-a")[0]["status"] == "released"


def test_reservation_prevents_gpu_overcommit_and_duplicate_model(repository):
    now = enroll_ready_gpu_host(repository)
    first = repository.reserve_model_capacity(
        reservation_id="reservation-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
    )
    assert first.accepted is True
    duplicate = repository.reserve_model_capacity(
        reservation_id="reservation-b", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
    )
    assert duplicate.accepted is False
    too_large = repository.reserve_model_capacity(
        reservation_id="reservation-c", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("model-b", ram=8192, vram=15000), now=now,
    )
    assert too_large.accepted is False
    assert "insufficient free GPU VRAM" in too_large.reasons


def test_reservation_rejects_stale_or_unready_host(repository):
    now = enroll_ready_gpu_host(repository)
    stale = repository.reserve_model_capacity(
        reservation_id="reservation-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(),
        now=now.replace(year=now.year + 1),
    )
    assert stale.accepted is False
    assert "heartbeat is stale" in stale.reasons[0]


def test_released_model_can_be_reserved_again(repository):
    now = enroll_ready_gpu_host(repository)
    first = repository.reserve_model_capacity(
        reservation_id="reservation-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
    )
    assert first.accepted
    assert repository.release_model_capacity(
        tenant_id="tenant-a", reservation_id="reservation-a", now=now,
    )
    second = repository.reserve_model_capacity(
        reservation_id="reservation-b", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
    )
    assert second.accepted


def test_reservation_does_not_combine_fragmented_vram_across_gpus(repository):
    now = enroll_ready_gpu_host(repository)
    report = HostCapacityReport(
        node_id="gpu-node-a", observed_at=now, cpu_count=32,
        ram_total_mb=131072, ram_available_mb=64000,
        disk_total_gb=1000, disk_free_gb=500,
        gpus=[
            GPUDevice(name="gpu-0", vram_total_mb=6144, vram_free_mb=6000),
            GPUDevice(name="gpu-1", vram_total_mb=6144, vram_free_mb=6000),
        ],
        gpu_runtime="cuda", runtime_ready=True,
    )
    credential = ("tenant-a".encode().hex() + "0" * 64)[:64]
    assert repository.record_model_host_heartbeat(
        tenant_id="tenant-a", credential_hash=credential, report=report,
    )
    decision = repository.reserve_model_capacity(
        reservation_id="reservation-fragmented", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("large-model", vram=10000), now=now,
    )
    assert decision.accepted is False
    assert "insufficient free GPU VRAM" in decision.reasons


def test_reservation_lease_renewal_and_expiry(repository):
    now = enroll_ready_gpu_host(repository)
    decision = repository.reserve_model_capacity(
        reservation_id="lease-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request(), now=now,
        lease_ttl_seconds=30,
    )
    assert decision.accepted
    assert decision.expires_at == now + timedelta(seconds=30)
    renewed_at = now + __import__("datetime").timedelta(seconds=10)
    expiry = repository.renew_model_capacity(
        tenant_id="tenant-a", reservation_id="lease-a", now=renewed_at,
        lease_ttl_seconds=60,
    )
    assert expiry == renewed_at + __import__("datetime").timedelta(seconds=60)
    expired_at = expiry + __import__("datetime").timedelta(seconds=1)
    assert repository.renew_model_capacity(
        tenant_id="tenant-a", reservation_id="lease-a", now=expired_at,
    ) is None
    assert repository.list_model_reservations(tenant_id="tenant-a")[0]["status"] == "expired"


def test_expired_lease_releases_capacity_for_another_model(repository):
    now = enroll_ready_gpu_host(repository)
    first = repository.reserve_model_capacity(
        reservation_id="lease-a", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("model-a", vram=15000), now=now,
        lease_ttl_seconds=30,
    )
    assert first.accepted
    second = repository.reserve_model_capacity(
        reservation_id="lease-b", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("model-b", vram=15000),
        now=now + __import__("datetime").timedelta(seconds=31),
        lease_ttl_seconds=60,
    )
    assert second.accepted
    rows = {row["reservation_id"]: row for row in repository.list_model_reservations(tenant_id="tenant-a")}
    assert rows["lease-a"]["status"] == "expired"
    assert rows["lease-b"]["status"] == "active"


def test_periodic_reaper_expires_only_due_tenant_reservations(repository):
    now = enroll_ready_gpu_host(repository)
    due = repository.reserve_model_capacity(
        reservation_id="reaper-due", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("due-model", vram=4000), now=now,
        lease_ttl_seconds=30,
    )
    later = repository.reserve_model_capacity(
        reservation_id="reaper-later", tenant_id="tenant-a",
        node_id="gpu-node-a", request=request("later-model", vram=4000), now=now,
        lease_ttl_seconds=90,
    )
    assert due.accepted and later.accepted
    reaped = repository.expire_model_reservations(
        tenant_id="tenant-a", now=now + timedelta(seconds=31),
    )
    assert reaped == 1
    rows = {row["reservation_id"]: row for row in repository.list_model_reservations(tenant_id="tenant-a")}
    assert rows["reaper-due"]["status"] == "expired"
    assert rows["reaper-later"]["status"] == "active"
    assert repository.expire_model_reservations(
        tenant_id="tenant-b", now=now + timedelta(seconds=100),
    ) == 0

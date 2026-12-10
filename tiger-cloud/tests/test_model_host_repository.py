from datetime import datetime, timezone

import pytest

from tiger_cloud.host_capacity import HostCapacityReport
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def repository(tmp_path):
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'hosts.db'}", create_schema=True)
    yield repo
    repo.close()


def report(node_id="gpu-node-a"):
    return HostCapacityReport(
        node_id=node_id, observed_at=datetime.now(timezone.utc),
        cpu_count=16, ram_total_mb=65536, ram_available_mb=48000,
        disk_total_gb=500, disk_free_gb=420, gpus=[], runtime_ready=False,
    )


def test_model_host_credentials_and_heartbeats_are_persisted_per_tenant(repository):
    repository.register_model_host(
        host_id="host-a", tenant_id="tenant-a", node_id="gpu-node-a",
        credential_hash="a" * 64, created_at=datetime.now(timezone.utc),
    )
    assert repository.list_model_hosts(tenant_id="tenant-a")[0]["status"] == "pending"
    assert repository.activate_model_host(host_id="host-a", tenant_id="tenant-a")
    assert repository.record_model_host_heartbeat(
        tenant_id="tenant-a", credential_hash="a" * 64, report=report(),
    )
    hosts = repository.list_model_hosts(tenant_id="tenant-a")
    assert hosts[0]["capacity_report"]["ram_total_mb"] == 65536
    assert hosts[0]["last_seen_at"] is not None
    assert repository.list_model_hosts(tenant_id="tenant-b") == []


def test_model_host_heartbeat_rejects_cross_tenant_and_wrong_node(repository):
    repository.register_model_host(
        host_id="host-a", tenant_id="tenant-a", node_id="gpu-node-a",
        credential_hash="a" * 64, created_at=datetime.now(timezone.utc),
    )
    repository.activate_model_host(host_id="host-a", tenant_id="tenant-a")
    assert not repository.record_model_host_heartbeat(
        tenant_id="tenant-b", credential_hash="a" * 64, report=report(),
    )
    assert not repository.record_model_host_heartbeat(
        tenant_id="tenant-a", credential_hash="a" * 64, report=report("spoofed-node"),
    )


def test_model_host_registration_rejects_duplicate_node_or_credential(repository):
    now = datetime.now(timezone.utc)
    repository.register_model_host(
        host_id="host-a", tenant_id="tenant-a", node_id="gpu-node-a",
        credential_hash="a" * 64, created_at=now,
    )
    with pytest.raises(ValueError, match="already registered"):
        repository.register_model_host(
            host_id="host-b", tenant_id="tenant-a", node_id="gpu-node-a",
            credential_hash="b" * 64, created_at=now,
        )
    with pytest.raises(ValueError, match="already registered"):
        repository.register_model_host(
            host_id="host-c", tenant_id="tenant-b", node_id="gpu-node-b",
            credential_hash="a" * 64, created_at=now,
        )


def test_physical_node_cannot_be_enrolled_by_two_tenants(repository):
    now = datetime.now(timezone.utc)
    repository.register_model_host(
        host_id="host-a", tenant_id="tenant-a", node_id="shared-gpu-node",
        credential_hash="a" * 64, created_at=now,
    )
    with pytest.raises(ValueError, match="already registered"):
        repository.register_model_host(
            host_id="host-b", tenant_id="tenant-b", node_id="shared-gpu-node",
            credential_hash="b" * 64, created_at=now,
        )

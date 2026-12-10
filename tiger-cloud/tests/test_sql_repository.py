import pytest

from tiger_cloud.domain import DeploymentRecord, DeploymentState, ModelRegistryRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def repository(tmp_path):
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}", create_schema=True)
    yield repo
    repo.close()


def test_service_and_deployment_survive_repository_restart(repository, tmp_path):
    repository.register_service(ServiceRecord(service_id="api", tenant_id="tenant-a", name="API", labels={"tier": "control"}))
    repository.create_deployment(DeploymentRecord(deployment_id="d-1", tenant_id="tenant-a", service_id="api", revision="abc"))
    repository.close()
    reopened = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}")
    try:
        assert reopened.list_services(tenant_id="tenant-a")[0].labels == {"tier": "control"}
        assert reopened.list_services(tenant_id="tenant-b") == []
        assert reopened.get_deployment("d-1", tenant_id="tenant-a").revision == "abc"
        assert reopened.get_deployment("d-1", tenant_id="tenant-b") is None
        assert [e.event_type for e in reopened.list_audit_events(tenant_id="tenant-a")] == ["deployment.created", "service.registered"]
        assert reopened.list_audit_events(tenant_id="tenant-b") == []
    finally:
        reopened.close()


def test_sql_repository_rejects_duplicate_service(repository):
    service = ServiceRecord(service_id="api", name="API")
    repository.register_service(service)
    with pytest.raises(ValueError, match="already exists"):
        repository.register_service(service)


def test_sql_repository_checks_service_tenant_ownership(repository):
    repository.register_service(ServiceRecord(service_id="private", tenant_id="tenant-a", name="Private"))
    with pytest.raises(KeyError, match="service not found"):
        repository.create_deployment(DeploymentRecord(deployment_id="d-cross", tenant_id="tenant-b", service_id="private"))


def test_sql_repository_enforces_lifecycle(repository):
    repository.register_service(ServiceRecord(service_id="api", name="API"))
    repository.create_deployment(DeploymentRecord(deployment_id="d-1", service_id="api"))
    with pytest.raises(InvalidTransition):
        repository.transition("d-1", DeploymentState.HEALTHY)
    for state in [DeploymentState.VALIDATING, DeploymentState.BUILDING, DeploymentState.DEPLOYING, DeploymentState.HEALTHY]:
        assert repository.transition("d-1", state).state is state
    events = repository.list_audit_events()
    assert len(events) == 6
    assert events[0].event_type == "deployment.transitioned"
    assert events[0].details == {"from": "deploying", "to": "healthy"}


def test_sql_model_registry_is_tenant_scoped_and_keeps_runtime_name(repository):
    tenant_a = ModelRegistryRecord(
        model_id="coder", tenant_id="tenant-a", model_name="qwen-coder:latest",
        provider="ollama", revision="rev-a", license="Apache-2.0",
        model_format="gguf", checksum_sha256="a" * 64,
        required_ram_mb=2048, required_vram_mb=0, capabilities=["code"],
    )
    tenant_b = tenant_a.model_copy(update={"tenant_id": "tenant-b", "model_name": "other-coder:latest"})
    repository.register_model(tenant_a)
    repository.register_model(tenant_b)

    assert repository.get_model("coder", tenant_id="tenant-a").model_name == "qwen-coder:latest"
    assert repository.get_model("coder", tenant_id="tenant-b").model_name == "other-coder:latest"
    assert repository.get_model("coder", tenant_id="tenant-c") is None
    assert [item.model_id for item in repository.list_models("tenant-a")] == ["coder"]


def test_sql_model_registry_rejects_duplicate_id_within_same_tenant(repository):
    record = ModelRegistryRecord(
        model_id="coder", tenant_id="tenant-a", model_name="qwen-coder:latest",
        provider="ollama", revision="rev-a", license="Apache-2.0",
        model_format="gguf", checksum_sha256="a" * 64,
        required_ram_mb=2048, required_vram_mb=0, capabilities=["code"],
    )
    repository.register_model(record)
    with pytest.raises(ValueError, match="already registered"):
        repository.register_model(record)


def test_sql_model_activation_state_update_is_tenant_scoped(repository):
    tenant_a = ModelRegistryRecord(
        model_id="coder", tenant_id="tenant-a", model_name="pending-name",
        provider="ollama", revision="rev-a", license="Apache-2.0",
        model_format="gguf", checksum_sha256="a" * 64,
        required_ram_mb=2048, required_vram_mb=0, capabilities=["code"],
    )
    tenant_b = tenant_a.model_copy(update={"tenant_id": "tenant-b", "model_name": "other-name"})
    repository.register_model(tenant_a)
    repository.register_model(tenant_b)
    activated = tenant_a.model_copy(update={"model_name": "tiger-abc123", "status": "ready"})
    repository.update_model(activated)
    assert repository.get_model("coder", "tenant-a").status == "ready"
    assert repository.get_model("coder", "tenant-a").model_name == "tiger-abc123"
    assert repository.get_model("coder", "tenant-b").model_name == "other-name"


def test_tenant_storage_usage_reservations_are_durable_and_isolated(repository, tmp_path):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    assert repository.reserve_storage_bytes(
        tenant_id="tenant-a", delta_bytes=7, quota_bytes=10, now=now,
    )
    assert not repository.reserve_storage_bytes(
        tenant_id="tenant-a", delta_bytes=4, quota_bytes=10, now=now,
    )
    assert repository.get_storage_usage(tenant_id="tenant-a") == 7
    assert repository.get_storage_usage(tenant_id="tenant-b") == 0

    assert repository.reserve_storage_bytes(
        tenant_id="tenant-b", delta_bytes=10, quota_bytes=10, now=now,
    )
    assert repository.release_storage_bytes(
        tenant_id="tenant-a", size_bytes=3, now=now,
    ) == 4
    assert repository.get_storage_usage(tenant_id="tenant-b") == 10

    repository.close()
    reopened = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}")
    try:
        assert reopened.get_storage_usage(tenant_id="tenant-a") == 4
        assert reopened.get_storage_usage(tenant_id="tenant-b") == 10
    finally:
        reopened.close()


def test_storage_object_lock_context_is_tenant_scoped(repository):
    with repository.storage_object_lock(tenant_id="tenant-a", object_key="docs/a.bin"):
        assert repository.get_storage_usage(tenant_id="tenant-a") == 0
    assert repository.get_storage_usage(tenant_id="tenant-b") == 0


def test_storage_usage_reconciliation_persists_exact_inventory_total(repository):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    assert repository.set_storage_usage(tenant_id="tenant-a", used_bytes=1234, now=now) == 1234
    assert repository.set_storage_usage(tenant_id="tenant-a", used_bytes=42, now=now) == 42
    assert repository.get_storage_usage(tenant_id="tenant-a") == 42
    assert repository.get_storage_usage(tenant_id="tenant-b") == 0


def test_storage_usage_counter_supports_multi_gibibyte_quotas(repository):
    from datetime import datetime, timezone

    five_gib = 5 * 1024**3
    repository.set_storage_usage(
        tenant_id="large-storage-tenant", used_bytes=five_gib,
        now=datetime.now(timezone.utc),
    )
    assert repository.get_storage_usage(tenant_id="large-storage-tenant") == five_gib

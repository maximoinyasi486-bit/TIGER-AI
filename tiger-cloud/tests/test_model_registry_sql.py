from datetime import datetime, timezone

from tiger_cloud.domain import ModelRegistryRecord
from tiger_cloud.sql_repository import SqlAlchemyRepository


def test_sql_model_registry_persists_and_scopes_by_tenant(tmp_path):
    database = tmp_path / "model-registry.sqlite3"
    repository = SqlAlchemyRepository(f"sqlite:///{database}", create_schema=True)
    model = ModelRegistryRecord(
        model_id="sql-qwen", tenant_id="tenant-a",
        model_name="Qwen local", provider="llama.cpp",
        license="Apache-2.0", model_format="gguf",
        quantization="Q4_K_M", context_length=4096,
        checksum_sha256="b" * 64, required_ram_mb=2048,
        required_vram_mb=0, capabilities=["chat", "coding"],
        created_at=datetime.now(timezone.utc),
    )
    saved = repository.register_model(model)
    assert saved.model_id == "sql-qwen"
    assert repository.get_model("sql-qwen", tenant_id="tenant-a").model_name == "Qwen local"
    assert repository.get_model("sql-qwen", tenant_id="tenant-b") is None
    assert repository.list_models(tenant_id="tenant-a")[0].checksum_sha256 == "b" * 64
    assert repository.list_models(tenant_id="tenant-b") == []
    assert repository.list_audit_events(tenant_id="tenant-a")[0].event_type == "model.registered"
    repository.close()

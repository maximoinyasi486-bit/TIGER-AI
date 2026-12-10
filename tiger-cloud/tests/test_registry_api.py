from datetime import datetime, timedelta, timezone

import pytest
from pathlib import Path

from fastapi.testclient import TestClient

import tiger_cloud.app as app_module

from tiger_cloud.app import app
from tiger_cloud.domain import NodeRecord
from tiger_cloud.registry import registry
from tiger_cloud.object_storage import ObjectAlreadyExistsError, ObjectNotFoundError, StoredObject


@pytest.fixture(autouse=True)
def reset_registry(monkeypatch):
    registry._objects.clear()
    registry._nodes.clear()
    registry._services.clear()
    registry._deployments.clear()
    registry._audit_events.clear()
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "test-secret-token")


@pytest.fixture
def client():
    return TestClient(app)


def headers():
    return {"Authorization": "Bearer test-secret-token"}


def test_control_routes_require_auth(client):
    response = client.get("/api/v1/services")
    assert response.status_code == 401


def test_control_routes_fail_closed_without_configured_token(client, monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_API_TOKEN")
    response = client.get("/api/v1/services")
    assert response.status_code == 503


def test_register_service_and_create_deployment(client):
    response = client.post(
        "/api/v1/services",
        json={"service_id": "model-runtime", "name": "Model Runtime"},
        headers=headers(),
    )
    assert response.status_code == 201
    response = client.post(
        "/api/v1/deployments",
        json={"deployment_id": "deploy-001", "service_id": "model-runtime", "revision": "abc123"},
        headers=headers(),
    )
    assert response.status_code == 201
    assert response.json()["state"] == "requested"
    audit = client.get("/api/v1/audit-events", headers=headers())
    assert audit.status_code == 200
    assert [event["event_type"] for event in audit.json()] == ["deployment.created", "service.registered"]


def test_deployment_state_machine_rejects_skipped_transition(client):
    client.post(
        "/api/v1/services",
        json={"service_id": "api", "name": "API"},
        headers=headers(),
    )
    client.post(
        "/api/v1/deployments",
        json={"deployment_id": "d-1", "service_id": "api"},
        headers=headers(),
    )
    invalid = client.post(
        "/api/v1/deployments/d-1/transitions",
        json={"state": "healthy"},
        headers=headers(),
    )
    assert invalid.status_code == 409
    for state in ["validating", "building", "deploying", "healthy"]:
        response = client.post(
            "/api/v1/deployments/d-1/transitions",
            json={"state": state},
            headers=headers(),
        )
        assert response.status_code == 200
        assert response.json()["state"] == state


def test_service_can_be_updated_and_retired_but_not_reactivated(client):
    created = client.post(
        "/api/v1/services",
        json={"service_id": "catalog", "name": "Catalog"},
        headers=headers(),
    )
    assert created.status_code == 201
    updated = client.put(
        "/api/v1/services/catalog",
        json={"name": "Catalog API", "endpoint": "https://catalog.internal"},
        headers=headers(),
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Catalog API"
    retired = client.delete("/api/v1/services/catalog", headers=headers())
    assert retired.status_code == 200
    assert retired.json()["status"] == "retired"
    blocked = client.put(
        "/api/v1/services/catalog",
        json={"name": "Catalog API v2"},
        headers=headers(),
    )
    assert blocked.status_code == 409


def test_retired_service_cannot_receive_new_deployments(client):
    client.post(
        "/api/v1/services",
        json={"service_id": "old-service", "name": "Old"},
        headers=headers(),
    )
    client.delete("/api/v1/services/old-service", headers=headers())
    response = client.post(
        "/api/v1/deployments",
        json={"deployment_id": "deploy-old", "service_id": "old-service"},
        headers=headers(),
    )
    assert response.status_code == 404


def test_service_heartbeat_is_recorded_and_audited(client):
    created = client.post(
        "/api/v1/services",
        json={"service_id": "heartbeat-api", "name": "Heartbeat API"},
        headers=headers(),
    )
    assert created.status_code == 201
    response = client.post("/api/v1/services/heartbeat-api/heartbeat", headers=headers())
    assert response.status_code == 200
    assert response.json()["last_heartbeat"] is not None
    audit = client.get("/api/v1/audit-events", headers=headers())
    assert audit.status_code == 200
    assert audit.json()[0]["event_type"] == "service.heartbeat"


def test_retired_service_cannot_send_heartbeat(client):
    client.post("/api/v1/services", json={"service_id": "retired-api", "name": "Retired"}, headers=headers())
    client.delete("/api/v1/services/retired-api", headers=headers())
    response = client.post("/api/v1/services/retired-api/heartbeat", headers=headers())
    assert response.status_code == 404


def test_control_token_rotation_accepts_previous_key_during_overlap(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "new-token")
    monkeypatch.setenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", '["old-token"]')
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer old-token"})
    assert response.status_code == 200
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer new-token"})
    assert response.status_code == 200


def test_invalid_token_rotation_configuration_fails_closed(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", "not-json")
    response = client.get("/api/v1/services", headers=headers())
    assert response.status_code == 503


def test_tenant_tokens_isolate_services_deployments_and_audit(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a": "secret-a",
        "tenant-b": "secret-b",
    }))
    headers_a = {"Authorization": "Bearer secret-a"}
    headers_b = {"Authorization": "Bearer secret-b"}
    created_a = client.post("/api/v1/services", json={"service_id": "svc-a", "name": "Tenant A"}, headers=headers_a)
    created_b = client.post("/api/v1/services", json={"service_id": "svc-b", "name": "Tenant B"}, headers=headers_b)
    assert created_a.status_code == 201
    assert created_a.json()["tenant_id"] == "tenant-a"
    assert created_b.status_code == 201
    assert created_b.json()["tenant_id"] == "tenant-b"
    assert [x["service_id"] for x in client.get("/api/v1/services", headers=headers_a).json()] == ["svc-a"]
    assert [x["service_id"] for x in client.get("/api/v1/services", headers=headers_b).json()] == ["svc-b"]
    assert client.post("/api/v1/deployments", json={"deployment_id": "d-a", "service_id": "svc-a"}, headers=headers_b).status_code == 404
    created_deploy = client.post("/api/v1/deployments", json={"deployment_id": "d-a", "service_id": "svc-a"}, headers=headers_a)
    assert created_deploy.status_code == 201
    assert created_deploy.json()["tenant_id"] == "tenant-a"
    assert client.post("/api/v1/deployments/d-a/transitions", json={"state": "validating"}, headers=headers_b).status_code == 404
    assert all(event["tenant_id"] == "tenant-a" for event in client.get("/api/v1/audit-events", headers=headers_a).json())
    assert all(event["tenant_id"] == "tenant-b" for event in client.get("/api/v1/audit-events", headers=headers_b).json())


def test_tenant_token_configuration_rejects_duplicate_token(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a": "same-secret", "tenant-b": "same-secret"
    }))
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer same-secret"})
    assert response.status_code == 503


def test_tenant_rbac_viewer_can_read_but_cannot_mutate(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-view": "viewer-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_ROLES", json.dumps({"tenant-view": "viewer"}))
    auth = {"Authorization": "Bearer viewer-secret"}
    assert client.get("/api/v1/services", headers=auth).status_code == 200
    denied = client.post(
        "/api/v1/services", json={"service_id": "viewer-svc", "name": "No write"}, headers=auth
    )
    assert denied.status_code == 403


def test_tenant_rbac_operator_can_deploy_but_cannot_retire(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-ops": "operator-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_ROLES", json.dumps({"tenant-ops": "operator"}))
    auth = {"Authorization": "Bearer operator-secret"}
    assert client.post(
        "/api/v1/services", json={"service_id": "ops-svc", "name": "Ops"}, headers=auth
    ).status_code == 201
    assert client.post(
        "/api/v1/deployments", json={"deployment_id": "ops-d", "service_id": "ops-svc"}, headers=auth
    ).status_code == 201
    assert client.delete("/api/v1/services/ops-svc", headers=auth).status_code == 403


def test_invalid_tenant_role_configuration_fails_closed(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-x": "secret-x"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_ROLES", json.dumps({"tenant-x": "superuser"}))
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer secret-x"})
    assert response.status_code == 503


def test_tenant_service_and_deployment_quotas_return_429(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-q": "quota-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_QUOTAS", json.dumps({
        "tenant-q": {"max_services": 1, "max_deployments": 1, "max_active_deployments": 1}
    }))
    auth = {"Authorization": "Bearer quota-secret"}
    assert client.post("/api/v1/services", json={"service_id": "quota-svc", "name": "Quota"}, headers=auth).status_code == 201
    denied_service = client.post("/api/v1/services", json={"service_id": "quota-svc-2", "name": "Over quota"}, headers=auth)
    assert denied_service.status_code == 429
    assert client.post("/api/v1/deployments", json={"deployment_id": "quota-d1", "service_id": "quota-svc"}, headers=auth).status_code == 201
    denied_deploy = client.post("/api/v1/deployments", json={"deployment_id": "quota-d2", "service_id": "quota-svc"}, headers=auth)
    assert denied_deploy.status_code == 429


def test_invalid_tenant_quota_configuration_fails_closed(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-q": "quota-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_QUOTAS", '{"tenant-q":{"max_services":-1}}')
    response = client.post(
        "/api/v1/services", json={"service_id": "invalid-quota", "name": "Invalid"},
        headers={"Authorization": "Bearer quota-secret"},
    )
    assert response.status_code == 503


def test_node_inventory_is_tenant_scoped_and_stale_heartbeat_recovers(client, monkeypatch):
    import json
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-node-a": "node-a-secret", "tenant-node-b": "node-b-secret",
    }))
    auth_a = {"Authorization": "Bearer node-a-secret"}
    auth_b = {"Authorization": "Bearer node-b-secret"}
    old = datetime.now(timezone.utc) - timedelta(minutes=5)
    registry.register_node(NodeRecord(
        node_id="gpu-node-a", hostname="gpu-01", cpu_cores=32,
        memory_mb=131072, gpu_count=1, gpu_memory_mb=49152,
        last_heartbeat=old,
    ), "tenant-node-a")
    assert client.get("/api/v1/nodes", headers=auth_a).json()[0]["status"] == "stale"
    assert client.get("/api/v1/nodes", headers=auth_b).json() == []
    heartbeat = client.post("/api/v1/nodes/gpu-node-a/heartbeat", headers=auth_a)
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "online"
    assert client.post("/api/v1/nodes/gpu-node-a/heartbeat", headers=auth_b).status_code == 404


def test_node_registration_validates_and_persists_resource_inventory(client):
    auth = headers()
    response = client.post("/api/v1/nodes", json={
        "node_id": "node-local-01", "hostname": "worker-01",
        "cpu_cores": 16, "memory_mb": 65536, "gpu_count": 2,
        "gpu_memory_mb": 49152, "labels": {"zone": "compute-a"},
    }, headers=auth)
    assert response.status_code == 201
    assert response.json()["gpu_count"] == 2
    node_token = response.json()["agent_token"]
    assert "agent_token_hash" not in response.json()
    listed = client.get("/api/v1/nodes", headers=auth)
    assert listed.status_code == 200
    assert listed.json()[0]["node_id"] == "node-local-01"
    assert "agent_token_hash" not in listed.json()[0]
    assert client.post(
        "/api/v1/nodes/node-local-01/heartbeat",
        headers={**auth, "X-Node-Token": "wrong-token"},
    ).status_code == 404
    assert client.post(
        "/api/v1/nodes/node-local-01/heartbeat",
        headers={**auth, "X-Node-Token": node_token},
    ).status_code == 200


class MemoryObjectStore:
    def __init__(self):
        self.items = {}

    def put_file_immutable(self, *, tenant_id, object_name, revision, file_path, content_type):
        key = (tenant_id, object_name, revision)
        if key in self.items:
            raise ObjectAlreadyExistsError("revision exists")
        body = Path(file_path).read_bytes()
        self.items[key] = (body, content_type)
        import hashlib
        return StoredObject(tenant_id, object_name, revision, hashlib.sha256(body).hexdigest(), len(body), content_type)

    def get_to_file(self, *, tenant_id, object_name, revision, destination_path):
        import hashlib
        key = (tenant_id, object_name, revision)
        if key not in self.items:
            raise ObjectNotFoundError(key)
        body, content_type = self.items[key]
        Path(destination_path).write_bytes(body)
        return StoredObject(tenant_id, object_name, revision, hashlib.sha256(body).hexdigest(), len(body), content_type)

    def delete(self, *, tenant_id, object_name, revision):
        self.items.pop((tenant_id, object_name, revision), None)


def test_object_storage_api_enforces_tenant_scope_and_streams_bytes(client, monkeypatch):
    import json
    store = MemoryObjectStore()
    monkeypatch.setattr(app_module, "object_store", store)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-store-a": "store-a-secret", "tenant-store-b": "store-b-secret",
    }))
    auth_a = {"Authorization": "Bearer store-a-secret"}
    auth_b = {"Authorization": "Bearer store-b-secret"}
    uploaded = client.put(
        "/api/v1/objects/models/qwen?revision=sha256-v1",
        content=b"large model payload",
        headers={**auth_a, "Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["tenant_id"] == "tenant-store-a"
    assert client.get("/api/v1/objects/models/qwen?revision=sha256-v1", headers=auth_b).status_code == 404
    downloaded = client.get("/api/v1/objects/models/qwen?revision=sha256-v1", headers=auth_a)
    assert downloaded.status_code == 200
    assert downloaded.content == b"large model payload"
    assert downloaded.headers["x-tiger-sha256"]
    deleted = client.delete("/api/v1/objects/models/qwen?revision=sha256-v1", headers=auth_a)
    assert deleted.status_code == 204


def test_audit_hash_chain_detects_in_memory_tampering(client):
    created = client.post(
        "/api/v1/services",
        json={"service_id": "audit-chain", "name": "Audit Chain"},
        headers=headers(),
    )
    assert created.status_code == 201
    verified = client.get("/api/v1/audit-events/verify", headers=headers())
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    original = registry._audit_events[0]
    registry._audit_events[0] = original.model_copy(update={"details": {"name": "tampered"}})
    verified = client.get("/api/v1/audit-events/verify", headers=headers())
    assert verified.json()["valid"] is False


def test_object_storage_api_enforces_tenant_byte_quota_and_cleans_up(client, monkeypatch):
    import json
    store = MemoryObjectStore()
    monkeypatch.setattr(app_module, "object_store", store)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-storage-q": "storage-quota-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_QUOTAS", json.dumps({"tenant-storage-q": {"max_storage_bytes": 8}}))
    auth = {"Authorization": "Bearer storage-quota-secret"}
    first = client.put(
        "/api/v1/objects/data/one?revision=v1", content=b"12345", headers=auth
    )
    assert first.status_code == 200
    second = client.put(
        "/api/v1/objects/data/two?revision=v1", content=b"123456", headers=auth
    )
    assert second.status_code == 429
    assert ("tenant-storage-q", "data/two", "v1") not in store.items
    assert repository_objects_for_test("tenant-storage-q") == 5


def repository_objects_for_test(tenant_id):
    return sum(
        item.size_bytes for item in registry._objects.values()
        if item.tenant_id == tenant_id
    )

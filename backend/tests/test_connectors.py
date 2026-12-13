import base64
import uuid

import pytest
from Crypto.Random import get_random_bytes

from backend.app.connectors import (
    ConnectorEncryptionNotConfigured,
    ConnectorNotFoundError,
    ConnectorStore,
)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "TIGER_AI_CONNECTOR_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(get_random_bytes(32)).decode(),
    )
    return ConnectorStore(str(tmp_path / "connectors.sqlite3"))


def test_credentials_are_encrypted_and_not_returned(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    token = "ghp-this-is-a-test-secret-token"
    item = store.create(owner, workspace, "github", "My GitHub", token, ["repo"])
    assert item["status"] == "configured"
    assert "secret" not in item
    assert store.get_secret(item["connector_id"], owner, workspace) == token

    import sqlite3
    with sqlite3.connect(store.database_url) as db:
        encrypted = db.execute(
            "SELECT encrypted_secret FROM connectors"
        ).fetchone()[0]
    assert token not in encrypted
    assert encrypted != token


def test_connector_is_isolated_by_owner_and_workspace(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    other_owner, other_workspace = uuid.uuid4(), uuid.uuid4()
    item = store.create(owner, workspace, "github", "GitHub", "secret-token")
    assert store.get(item["connector_id"], other_owner, other_workspace) is None
    with pytest.raises(ConnectorNotFoundError):
        store.get_secret(item["connector_id"], other_owner, other_workspace)


def test_list_is_workspace_scoped(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    other_workspace = uuid.uuid4()
    store.create(owner, workspace, "github", "GitHub", "token-a")
    store.create(owner, other_workspace, "gitlab", "GitLab", "token-b")
    assert len(store.list(owner, workspace)) == 1


def test_disconnect_erases_credential(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    item = store.create(owner, workspace, "github", "GitHub", "secret-token")
    disconnected = store.disconnect(item["connector_id"], owner, workspace)
    assert disconnected["status"] == "disconnected"
    with pytest.raises(ConnectorNotFoundError):
        store.get_secret(item["connector_id"], owner, workspace)


def test_connection_check_records_status_and_audit(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    item = store.create(owner, workspace, "github", "GitHub", "secret-token")
    checked = store.record_check(item["connector_id"], owner, workspace, True)
    assert checked["status"] == "connected"
    actions = [entry["action"] for entry in store.audit_logs(owner, workspace)]
    assert "credential_created" in actions
    assert "connection_check_succeeded" in actions


def test_missing_encryption_key_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("TIGER_AI_CONNECTOR_ENCRYPTION_KEY", raising=False)
    store = ConnectorStore(str(tmp_path / "connectors.sqlite3"))
    with pytest.raises(ConnectorEncryptionNotConfigured):
        store.create(uuid.uuid4(), uuid.uuid4(), "github", "GitHub", "token")


def test_invalid_provider_and_empty_secret_are_rejected(store):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    with pytest.raises(ValueError):
        store.create(owner, workspace, "GitHub!", "GitHub", "token")
    with pytest.raises(ValueError):
        store.create(owner, workspace, "github", "GitHub", "")


def test_tampered_ciphertext_is_rejected(store, tmp_path):
    owner, workspace = uuid.uuid4(), uuid.uuid4()
    item = store.create(owner, workspace, "github", "GitHub", "secret-token")
    import sqlite3
    with sqlite3.connect(store.database_url) as db:
        value = db.execute(
            "SELECT encrypted_secret FROM connectors"
        ).fetchone()[0]
        changed = ("A" if value[0] != "A" else "B") + value[1:]
        db.execute(
            "UPDATE connectors SET encrypted_secret=?", (changed,)
        )
    with pytest.raises(ConnectorEncryptionNotConfigured):
        store.get_secret(item["connector_id"], owner, workspace)


def test_ciphertext_cannot_be_reused_for_another_connector(store):
    import sqlite3

    owner, workspace = uuid.uuid4(), uuid.uuid4()
    first = store.create(owner, workspace, "github", "GitHub One", "secret-one")
    second = store.create(owner, workspace, "github", "GitHub Two", "secret-two")

    with sqlite3.connect(store.database_url) as db:
        first_ciphertext = db.execute(
            "SELECT encrypted_secret FROM connectors WHERE connector_id=?",
            (first["connector_id"],),
        ).fetchone()[0]
        db.execute(
            "UPDATE connectors SET encrypted_secret=? WHERE connector_id=?",
            (first_ciphertext, second["connector_id"]),
        )

    with pytest.raises(ConnectorEncryptionNotConfigured):
        store.get_secret(second["connector_id"], owner, workspace)


def test_invalid_base64_encryption_key_is_rejected(tmp_path, monkeypatch):
    invalid_key = base64.urlsafe_b64encode(get_random_bytes(32)).decode() + "!"
    monkeypatch.setenv("TIGER_AI_CONNECTOR_ENCRYPTION_KEY", invalid_key)
    store = ConnectorStore(str(tmp_path / "invalid-key.sqlite3"))

    with pytest.raises(ConnectorEncryptionNotConfigured):
        store.create(uuid.uuid4(), uuid.uuid4(), "github", "GitHub", "token")


def test_invalid_base64_ciphertext_is_rejected(store):
    import sqlite3

    owner, workspace = uuid.uuid4(), uuid.uuid4()
    item = store.create(owner, workspace, "github", "GitHub", "secret-token")

    with sqlite3.connect(store.database_url) as db:
        db.execute(
            "UPDATE connectors SET encrypted_secret=? WHERE connector_id=?",
            ("invalid!base64", item["connector_id"]),
        )

    with pytest.raises(ConnectorEncryptionNotConfigured):
        store.get_secret(item["connector_id"], owner, workspace)

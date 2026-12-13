from datetime import datetime, timezone

import pytest

from backend.app.task_store import SQLiteTaskStore


def test_failure_log_redacts_secrets_and_lists_by_workspace(tmp_path):
    store = SQLiteTaskStore(tmp_path / "failures.sqlite3")
    owner_id, workspace_id = store.create_user(
        "failure@example.test",
        "test-password-hash",
        datetime.now(timezone.utc).isoformat(),
    )

    failure_id = store.record_failure(
        stage="planning",
        error=ValueError("token=supersecret123"),
        owner_id=owner_id,
        workspace_id=workspace_id,
        traceback_text="Authorization: Bearer abc123",
    )

    failures = store.list_failures(owner_id, workspace_id)

    assert len(failures) == 1
    assert failures[0]["failure_id"] == str(failure_id)
    assert "supersecret123" not in failures[0]["error_message"]
    assert "abc123" not in failures[0]["traceback_text"]
    assert "[REDACTED]" in failures[0]["error_message"]
    assert "[REDACTED]" in failures[0]["traceback_text"]


def test_failure_status_is_scoped_and_validated(tmp_path):
    store = SQLiteTaskStore(tmp_path / "failures.sqlite3")
    owner_id, workspace_id = store.create_user(
        "owner@example.test",
        "test-hash",
        datetime.now(timezone.utc).isoformat(),
    )
    other_owner, other_workspace = store.create_user(
        "other@example.test",
        "test-hash",
        datetime.now(timezone.utc).isoformat(),
    )

    failure_id = store.record_failure(
        "execution",
        RuntimeError("test failure"),
        owner_id=owner_id,
        workspace_id=workspace_id,
    )

    assert not store.update_failure_status(
        failure_id, other_owner, other_workspace, "resolved"
    )
    assert store.update_failure_status(
        failure_id, owner_id, workspace_id, "resolved"
    )
    assert store.list_failures(owner_id, workspace_id)[0]["status"] == "resolved"

    with pytest.raises(ValueError, match="Invalid failure status"):
        store.update_failure_status(
            failure_id, owner_id, workspace_id, "unknown"
        )


@pytest.mark.parametrize(
    "value,secret",
    [
        ('{"token": "my secret value"}', "my secret value"),
        ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ],
)
def test_failure_redaction_handles_quoted_and_basic_auth_secrets(
    tmp_path, value, secret
):
    store = SQLiteTaskStore(tmp_path / "redaction.sqlite3")
    redacted = store._redact_failure_text(value)
    assert secret not in redacted
    assert "[REDACTED]" in redacted

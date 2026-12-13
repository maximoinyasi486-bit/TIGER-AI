from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore

SECRET = "test-secret-value-with-at-least-32-bytes"
PASSWORD = "correct-horse-battery-staple"


def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", SECRET)
    monkeypatch.setenv("TIGER_AI_DATABASE_PATH", str(tmp_path / "accounts.sqlite3"))
    for key in ("TIGER_AI_POSTGRES_URL", "TIGER_AI_SMTP_HOST", "TIGER_AI_SMTP_FROM", "TIGER_AI_SMTP_USERNAME", "TIGER_AI_SMTP_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    app.state.task_store = SQLiteTaskStore(tmp_path / "accounts.sqlite3")
    return TestClient(app)


def register(client, email):
    result = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert result.status_code == 201
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def captured_token(client, headers, monkeypatch, sender=None):
    sent = {}
    def capture(email, url):
        sent.update(email=email, url=url)
    monkeypatch.setattr("backend.app.main.send_verification_email", sender or capture)
    response = client.post("/auth/email/verification-request", headers=headers)
    assert response.status_code == 200
    token = parse_qs(urlparse(sent["url"]).fragment.split("?", 1)[1])["token"][0] if sent else None
    return response, token, sent


def test_token_is_cryptographically_random_and_only_hash_is_persisted(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "hash@example.com")
        response, token, _ = captured_token(client, headers, monkeypatch)
        assert response.json()["delivery"] == "sent"
        assert len(token) >= 40
        with app.state.task_store._connect() as db:
            row = db.execute("SELECT token_hash FROM email_verification_tokens").fetchone()
        assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in row["token_hash"]
        assert token not in str(dict(row))


def test_valid_confirmation_is_single_use_and_account_scoped(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        owner = register(client, "owner@example.com")
        other = register(client, "other@example.com")
        _, token, _ = captured_token(client, owner, monkeypatch)
        assert client.post("/auth/email/confirm", headers=other, json={"token": token}).status_code == 400
        success = client.post("/auth/email/confirm", headers=owner, json={"token": token})
        assert success.status_code == 200
        assert client.get("/auth/me", headers=owner).json()["email_verified"] is True
        assert client.post("/auth/email/confirm", headers=owner, json={"token": token}).status_code == 400
        assert client.get("/cloud/overview", headers=owner).status_code == 403


def test_expired_and_revoked_tokens_are_rejected(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "expiry@example.com")
        _, token, _ = captured_token(client, headers, monkeypatch)
        with app.state.task_store._connect() as db:
            db.execute("UPDATE email_verification_tokens SET expires_at=?,created_at=?", ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()))
        assert client.post("/auth/email/confirm", headers=headers, json={"token": token}).status_code == 400
        assert client.get("/auth/me", headers=headers).json()["email_verified"] is False

        # A later issue revokes the outstanding row.
        _, old_token, _ = captured_token(client, headers, monkeypatch)
        with app.state.task_store._connect() as db:
            db.execute("UPDATE email_verification_tokens SET created_at=?", ((datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(),))
        _, new_token, _ = captured_token(client, headers, monkeypatch)
        assert old_token != new_token
        assert client.post("/auth/email/confirm", headers=headers, json={"token": old_token}).status_code == 400
        assert client.post("/auth/email/confirm", headers=headers, json={"token": new_token}).status_code == 200


def test_email_change_revokes_tokens_and_clears_verification(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "before@example.com")
        _, token, _ = captured_token(client, headers, monkeypatch)
        changed = client.post("/auth/email/change", headers=headers, json={"email": "after@example.com", "password": PASSWORD})
        assert changed.status_code == 200
        assert client.post("/auth/email/confirm", headers=headers, json={"token": token}).status_code == 400
        me = client.get("/auth/me", headers=headers).json()
        assert me["email"] == "after@example.com"
        assert me["email_verified"] is False


def test_smtp_unavailable_failure_and_enumeration_safe_response(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        first = register(client, "first@example.com")
        second = register(client, "second@example.com")
        unavailable = client.post("/auth/email/verification-request", headers=first)
        assert unavailable.json()["status"] == "accepted"
        assert unavailable.json()["delivery"] == "unavailable"
        # Account identity does not change the generic endpoint message.
        monkeypatch.setattr("backend.app.main.send_verification_email", lambda *_: (_ for _ in ()).throw(__import__("backend.app.email_service", fromlist=["EmailDeliveryError"]).EmailDeliveryError()))
        failed = client.post("/auth/email/verification-request", headers=second)
        assert failed.json()["status"] == "accepted"
        assert failed.json()["delivery"] == "failed"
        assert failed.json()["message"] == unavailable.json()["message"]


def test_developer_cloud_unlocked_only_after_email_confirmation(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "maximoinyasi486@gmail.com")
        assert client.get("/cloud/overview", headers=headers).status_code == 403
        _, token, _ = captured_token(client, headers, monkeypatch)
        assert client.post("/auth/email/confirm", headers=headers, json={"token": token}).status_code == 200
        assert client.get("/auth/me", headers=headers).json()["developer_access"] is True
        assert client.get("/cloud/overview", headers=headers).status_code == 200


def test_normal_user_keeps_tiger_ai_and_gets_cloud_403(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "normal@example.com")
        assert client.get("/tasks", headers=headers).status_code == 200
        assert client.get("/cloud/overview", headers=headers).status_code == 403


def test_confirmation_rejects_random_invalid_token(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    with client:
        headers = register(client, "invalid@example.com")
        result = client.post("/auth/email/confirm", headers=headers, json={"token": "x" * 43})
        assert result.status_code == 400

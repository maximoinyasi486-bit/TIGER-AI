"""AES-256-GCM encrypted, workspace-scoped connector credential storage."""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

from .database import connect_database


class ConnectorEncryptionNotConfigured(RuntimeError):
    pass


class ConnectorNotFoundError(LookupError):
    pass


class ConnectorStore:
    def __init__(self, database_url: str):
        self.database_url = str(database_url)
        with connect_database(self.database_url) as c:
            c.execute("""
                CREATE TABLE IF NOT EXISTS connectors (
                    connector_id TEXT PRIMARY KEY,
                    owner_user_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    encrypted_secret TEXT,
                    scopes_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_checked_at TEXT
                )
            """)
            c.execute("""
                CREATE INDEX IF NOT EXISTS idx_connectors_workspace
                ON connectors(owner_user_id, workspace_id, provider)
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS connector_audit_logs (
                    audit_id TEXT PRIMARY KEY,
                    connector_id TEXT NOT NULL,
                    owner_user_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            c.execute("""
                CREATE INDEX IF NOT EXISTS idx_connector_audit_workspace
                ON connector_audit_logs(owner_user_id, workspace_id, created_at)
            """)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _key():
        value = os.getenv("TIGER_AI_CONNECTOR_ENCRYPTION_KEY", "").strip()
        if not value:
            raise ConnectorEncryptionNotConfigured(
                "Connector encryption key is not configured"
            )
        try:
            key = base64.b64decode(
                value.encode("ascii"), altchars=b"-_", validate=True
            )
        except Exception:
            raise ConnectorEncryptionNotConfigured(
                "Connector encryption key is invalid"
            ) from None
        if len(key) != 32:
            raise ConnectorEncryptionNotConfigured(
                "Connector encryption key must decode to exactly 32 bytes"
            )
        return key

    @staticmethod
    def _aad(connector_id, owner_id, workspace_id):
        return json.dumps(
            ["tiger-ai-connector:v1", str(connector_id),
             str(owner_id), str(workspace_id)],
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def _encrypt(cls, plaintext, aad):
        cipher = AES.new(cls._key(), AES.MODE_GCM, nonce=get_random_bytes(12))
        cipher.update(aad)
        ciphertext, tag = cipher.encrypt_and_digest(plaintext.encode("utf-8"))
        payload = cipher.nonce + tag + ciphertext
        return base64.urlsafe_b64encode(payload).decode("ascii")

    @classmethod
    def _decrypt(cls, encoded, aad):
        try:
            payload = base64.b64decode(
                encoded.encode("ascii"), altchars=b"-_", validate=True
            )
            if len(payload) < 28:
                raise ValueError("Invalid encrypted payload")
            nonce, tag, ciphertext = payload[:12], payload[12:28], payload[28:]
            cipher = AES.new(cls._key(), AES.MODE_GCM, nonce=nonce)
            cipher.update(aad)
            return cipher.decrypt_and_verify(ciphertext, tag).decode("utf-8")
        except ConnectorEncryptionNotConfigured:
            raise
        except Exception:
            raise ConnectorEncryptionNotConfigured(
                "Connector credential could not be decrypted or authenticated"
            ) from None

    @staticmethod
    def _validate(provider, display_name, secret, scopes):
        if not isinstance(provider, str) or not re.fullmatch(
            r"[a-z][a-z0-9_-]{1,39}", provider
        ):
            raise ValueError("Invalid connector provider")
        if not isinstance(display_name, str) or not display_name.strip():
            raise ValueError("Connector display name is required")
        if len(display_name.strip()) > 120:
            raise ValueError("Connector display name is too long")
        if not isinstance(secret, str) or not secret.strip():
            raise ValueError("Connector credential is required")
        if len(secret) > 65536:
            raise ValueError("Connector credential is too large")
        if not isinstance(scopes, (list, tuple)) or len(scopes) > 100:
            raise ValueError("Invalid connector scopes")
        clean_scopes = []
        for scope in scopes:
            if not isinstance(scope, str) or not scope.strip() or len(scope) > 128:
                raise ValueError("Invalid connector scope")
            clean_scopes.append(scope.strip())
        return provider, display_name.strip(), secret, sorted(set(clean_scopes))

    @staticmethod
    def _public(row):
        if row is None:
            return None
        return {
            "connector_id": row["connector_id"],
            "provider": row["provider"],
            "display_name": row["display_name"],
            "scopes": json.loads(row["scopes_json"]),
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_checked_at": row["last_checked_at"],
        }

    def _audit(self, c, connector_id, owner_id, workspace_id, action, details=None):
        c.execute(
            """INSERT INTO connector_audit_logs
            (audit_id, connector_id, owner_user_id, workspace_id,
             action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid4()), str(connector_id), str(owner_id),
                str(workspace_id), action,
                json.dumps(details or {}, separators=(",", ":")),
                self._now(),
            ),
        )

    def create(self, owner_id, workspace_id, provider, display_name, secret, scopes=()):
        provider, display_name, secret, scopes = self._validate(
            provider, display_name, secret, scopes
        )
        connector_id = str(uuid4())
        aad = self._aad(connector_id, owner_id, workspace_id)
        encrypted = self._encrypt(secret, aad)
        now = self._now()
        with connect_database(self.database_url) as c:
            c.execute(
                """INSERT INTO connectors
                (connector_id, owner_user_id, workspace_id, provider,
                 display_name, encrypted_secret, scopes_json, status,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'configured', ?, ?)""",
                (
                    connector_id, str(owner_id), str(workspace_id), provider,
                    display_name, encrypted,
                    json.dumps(scopes, separators=(",", ":")), now, now,
                ),
            )
            self._audit(
                c, connector_id, owner_id, workspace_id, "credential_created",
                {"provider": provider, "scopes": scopes},
            )
        return self.get(connector_id, owner_id, workspace_id)

    def get(self, connector_id, owner_id, workspace_id):
        with connect_database(self.database_url) as c:
            row = c.execute(
                """SELECT * FROM connectors
                WHERE connector_id=? AND owner_user_id=? AND workspace_id=?""",
                (str(connector_id), str(owner_id), str(workspace_id)),
            ).fetchone()
        return self._public(row)

    def list(self, owner_id, workspace_id, limit=100):
        limit = max(1, min(int(limit), 200))
        with connect_database(self.database_url) as c:
            rows = c.execute(
                """SELECT * FROM connectors
                WHERE owner_user_id=? AND workspace_id=?
                ORDER BY created_at DESC LIMIT ?""",
                (str(owner_id), str(workspace_id), limit),
            ).fetchall()
        return [self._public(row) for row in rows]

    def get_secret(self, connector_id, owner_id, workspace_id):
        with connect_database(self.database_url) as c:
            row = c.execute(
                """SELECT encrypted_secret, status FROM connectors
                WHERE connector_id=? AND owner_user_id=? AND workspace_id=?""",
                (str(connector_id), str(owner_id), str(workspace_id)),
            ).fetchone()
        if row is None or row["status"] == "disconnected" or not row["encrypted_secret"]:
            raise ConnectorNotFoundError("Active connector credential not found")
        aad = self._aad(connector_id, owner_id, workspace_id)
        return self._decrypt(row["encrypted_secret"], aad)

    def disconnect(self, connector_id, owner_id, workspace_id):
        now = self._now()
        with connect_database(self.database_url) as c:
            cur = c.execute(
                """UPDATE connectors
                SET encrypted_secret=NULL, status='disconnected', updated_at=?
                WHERE connector_id=? AND owner_user_id=? AND workspace_id=?""",
                (now, str(connector_id), str(owner_id), str(workspace_id)),
            )
            if cur.rowcount == 0:
                raise ConnectorNotFoundError("Connector not found")
            self._audit(
                c, connector_id, owner_id, workspace_id, "credential_disconnected"
            )
        return self.get(connector_id, owner_id, workspace_id)

    def record_check(self, connector_id, owner_id, workspace_id, success):
        now = self._now()
        status = "connected" if success else "error"
        with connect_database(self.database_url) as c:
            cur = c.execute(
                """UPDATE connectors SET status=?, last_checked_at=?, updated_at=?
                WHERE connector_id=? AND owner_user_id=? AND workspace_id=?
                AND encrypted_secret IS NOT NULL""",
                (status, now, now, str(connector_id), str(owner_id), str(workspace_id)),
            )
            if cur.rowcount == 0:
                raise ConnectorNotFoundError("Active connector not found")
            self._audit(
                c, connector_id, owner_id, workspace_id,
                "connection_check_succeeded" if success else "connection_check_failed",
            )
        return self.get(connector_id, owner_id, workspace_id)

    def audit_logs(self, owner_id, workspace_id, limit=100):
        limit = max(1, min(int(limit), 200))
        with connect_database(self.database_url) as c:
            rows = c.execute(
                """SELECT connector_id, action, details_json, created_at
                FROM connector_audit_logs
                WHERE owner_user_id=? AND workspace_id=?
                ORDER BY created_at DESC LIMIT ?""",
                (str(owner_id), str(workspace_id), limit),
            ).fetchall()
        return [
            {
                "connector_id": row["connector_id"],
                "action": row["action"],
                "details": json.loads(row["details_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

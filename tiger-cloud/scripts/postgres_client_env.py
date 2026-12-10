"""Safe PostgreSQL client environment construction for TIGER CLOUD operations."""
from __future__ import annotations

import os

from sqlalchemy.engine import make_url


def postgres_client_environment() -> dict[str, str]:
    raw_url = os.getenv("TIGER_CLOUD_BACKUP_DATABASE_URL") or os.getenv("TIGER_CLOUD_DATABASE_URL")
    if not raw_url:
        raise RuntimeError("TIGER_CLOUD_BACKUP_DATABASE_URL or TIGER_CLOUD_DATABASE_URL is required")
    url = make_url(raw_url)
    if not url.drivername.startswith("postgresql"):
        raise RuntimeError("Configured backup database URL must use PostgreSQL")
    env = os.environ.copy()
    fields = {
        "PGHOST": url.host,
        "PGPORT": str(url.port) if url.port else None,
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": url.database,
    }
    for key, value in fields.items():
        if value is not None:
            env[key] = value
    for key in ("sslmode", "sslrootcert", "sslcert", "sslkey", "application_name"):
        value = url.query.get(key)
        if value is not None:
            env["PGAPPNAME" if key == "application_name" else "PG" + key.upper()] = str(value)
    return env

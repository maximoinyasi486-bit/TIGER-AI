"""User-controlled, workspace-scoped project memory contracts."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


_SENSITIVE_KEY = re.compile(r"(password|secret|token|api[_-]?key|private[_-]?key|credential)", re.I)
_SENSITIVE_VALUE = re.compile(r"(-----BEGIN [A-Z ]*PRIVATE KEY-----|\bBearer\s+[A-Za-z0-9._~+/=-]{12,}|\bsk-[A-Za-z0-9]{16,})", re.I)


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=8000)
    category: str = Field(default="project", pattern=r"^(project|preference|instruction|fact)$")
    retention_days: int = Field(default=90, ge=1, le=365)

    @field_validator("key")
    @classmethod
    def safe_key(cls, value: str) -> str:
        value = value.strip()
        if not value or _SENSITIVE_KEY.search(value):
            raise ValueError("Memory keys cannot describe credentials or secrets")
        return value

    @field_validator("value")
    @classmethod
    def safe_value(cls, value: str) -> str:
        value = value.strip()
        if not value or _SENSITIVE_VALUE.search(value):
            raise ValueError("Credential-like values must not be stored in project memory")
        return value


class ProjectMemory(BaseModel):
    memory_id: UUID = Field(default_factory=uuid4)
    key: str
    value: str
    category: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime

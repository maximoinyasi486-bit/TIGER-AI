"""Validated model manifests and deterministic resource-aware model selection."""
from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ModelFormat(StrEnum):
    GGUF = "gguf"
    SAFETENSORS = "safetensors"
    OLLAMA = "ollama"
    UNKNOWN = "unknown"


class ModelManifest(BaseModel):
    model_id: str = Field(min_length=1, max_length=128)
    runtime_model_id: str = Field(min_length=1, max_length=256)
    model_name: str = Field(min_length=1, max_length=256)
    revision: str = Field(min_length=1, max_length=128)
    license: str = Field(min_length=1, max_length=128)
    model_format: ModelFormat
    quantization: str | None = Field(default=None, max_length=64)
    context_length: int = Field(ge=1, le=2_000_000)
    checksum_sha256: str = Field(min_length=64, max_length=64)
    artifact_size_bytes: int | None = Field(default=None, ge=1)
    required_ram_mb: int = Field(ge=1)
    required_cpu_cores: int = Field(default=1, ge=1)
    required_vram_mb: int = Field(default=0, ge=0)
    runtime_compatibility: list[str] = Field(min_length=1)
    capabilities: list[str] = Field(min_length=1)
    source_url: HttpUrl | None = None
    provenance: str = Field(min_length=1, max_length=512)
    selection_priority: int = Field(default=0, ge=-1000, le=1000)

    @field_validator("checksum_sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
            raise ValueError("checksum_sha256 must be a 64-character hexadecimal digest")
        return value.lower()


class ResourceSnapshot(BaseModel):
    available_ram_mb: int = Field(ge=1)
    available_vram_mb: int = Field(default=0, ge=0)
    cpu_cores: int = Field(ge=1)
    runtime: str = Field(min_length=1, max_length=64)


def select_compatible_model(
    manifests: list[ModelManifest],
    resources: ResourceSnapshot,
    *,
    capability: str | None = None,
) -> ModelManifest | None:
    """Select deterministically from manifests that fit measured available resources."""
    candidates = [
        item for item in manifests
        if item.required_ram_mb <= resources.available_ram_mb
        and item.required_cpu_cores <= resources.cpu_cores
        and item.required_vram_mb <= resources.available_vram_mb
        and resources.runtime in item.runtime_compatibility
        and (capability is None or capability in item.capabilities)
    ]
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda item: (
            -item.selection_priority,
            -item.context_length,
            item.required_ram_mb,
            item.model_id,
        ),
    )[0]

"""Typed allowlisted tool dispatch with approval, timeout and size boundaries."""
from __future__ import annotations

import asyncio
import json
from enum import StrEnum
from typing import Any, Awaitable, Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class RiskLevel(StrEnum):
    READ_ONLY = "read_only"
    REVERSIBLE = "reversible"
    HIGH_IMPACT = "high_impact"


class ToolSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.-]+$")
    description: str = Field(min_length=1, max_length=500)
    risk: RiskLevel
    requires_approval: bool = False
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    max_result_bytes: int = Field(default=65_536, ge=1, le=1_048_576)


class ApprovalRequired(PermissionError):
    """Raised when a tool requires explicit approval before execution."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        step_id: str | None = None,
        title: str | None = None,
        arguments: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.tool_name = tool_name
        self.step_id = step_id
        self.title = title
        self.arguments = dict(arguments or {})


class UnknownToolError(LookupError):
    pass


class ToolArgumentError(ValueError):
    pass


class ToolExecutionTimeout(TimeoutError):
    pass


class ToolResultError(ValueError):
    pass


ToolHandler = Callable[..., Awaitable[dict[str, Any]]]


def _contains_secret_argument(value: Any) -> bool:
    sensitive = ("password", "secret", "token", "authorization", "api_key", "private_key")
    if isinstance(value, Mapping):
        return any(
            any(part in str(key).lower() for part in sensitive)
            or _contains_secret_argument(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_secret_argument(item) for item in value)
    return False


class ToolGateway:
    """Allowlisted dispatch; each registered tool must declare a Pydantic input model."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, type[BaseModel], ToolHandler, bool]] = {}

    def register(
        self,
        spec: ToolSpec,
        arguments_model: type[BaseModel],
        handler: ToolHandler,
        *,
        contextual: bool = False,
    ) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        if not issubclass(arguments_model, BaseModel):
            raise TypeError("Tool arguments_model must be a Pydantic model")
        self._tools[spec.name] = (spec, arguments_model, handler, contextual)

    def describe(self) -> tuple[ToolSpec, ...]:
        return tuple(spec for spec, _, _, _ in self._tools.values())

    async def invoke(
        self,
        name: str,
        arguments: Mapping[str, Any],
        *,
        approved: bool = False,
        step_requires_approval: bool = False,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        registered = self._tools.get(name)
        if registered is None:
            raise UnknownToolError(name)
        spec, arguments_model, handler, contextual = registered
        needs_approval = (
            spec.requires_approval
            or spec.risk is RiskLevel.HIGH_IMPACT
            or step_requires_approval
        )
        if needs_approval and not approved:
            raise ApprovalRequired(f"Explicit approval required for tool '{name}'")
        if not isinstance(arguments, Mapping):
            raise ToolArgumentError("Tool arguments must be an object")
        unknown_fields = set(arguments) - set(arguments_model.model_fields)
        if unknown_fields:
            raise ToolArgumentError("Tool arguments contain unknown fields")
        if _contains_secret_argument(arguments):
            raise ToolArgumentError("Tool arguments must not contain secrets; tools must read server-side secrets")
        try:
            validated = arguments_model.model_validate(dict(arguments))
        except ValidationError as error:
            raise ToolArgumentError("Tool arguments failed schema validation") from error
        safe_arguments = validated.model_dump(mode="json")
        try:
            if contextual:
                if context is None:
                    raise ToolArgumentError("This tool requires trusted task context")
                result = await asyncio.wait_for(
                    handler(safe_arguments, dict(context)), timeout=spec.timeout_seconds,
                )
            else:
                result = await asyncio.wait_for(
                    handler(safe_arguments), timeout=spec.timeout_seconds,
                )
        except asyncio.TimeoutError as error:
            raise ToolExecutionTimeout(f"Tool '{name}' exceeded its execution timeout") from error
        if not isinstance(result, dict):
            raise ToolResultError(f"Tool '{name}' must return a JSON object")
        try:
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as error:
            raise ToolResultError(f"Tool '{name}' returned a non-JSON result") from error
        if len(encoded) > spec.max_result_bytes:
            raise ToolResultError(f"Tool '{name}' result exceeded its size limit")
        return result

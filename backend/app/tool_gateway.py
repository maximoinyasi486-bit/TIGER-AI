"""Policy boundary for tools; no tool is executed by this module."""
from enum import StrEnum
from typing import Any, Awaitable, Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field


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


class ApprovalRequired(PermissionError):
    """Raised when a tool requires explicit approval before execution."""


class UnknownToolError(LookupError):
    pass


ToolHandler = Callable[[Mapping[str, Any]], Awaitable[dict[str, Any]]]


class ToolGateway:
    """Allowlisted dispatch with approval checks and bounded registration."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        self._tools[spec.name] = (spec, handler)

    def describe(self) -> tuple[ToolSpec, ...]:
        return tuple(spec for spec, _ in self._tools.values())

    async def invoke(
        self,
        name: str,
        arguments: Mapping[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        registered = self._tools.get(name)
        if registered is None:
            raise UnknownToolError(name)
        spec, handler = registered
        needs_approval = spec.requires_approval or spec.risk is RiskLevel.HIGH_IMPACT
        if needs_approval and not approved:
            raise ApprovalRequired(f"Explicit approval required for tool '{name}'")
        return await handler(arguments)

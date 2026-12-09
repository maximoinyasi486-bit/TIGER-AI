import asyncio

import pytest
from pydantic import BaseModel, ConfigDict, Field

from backend.app.tool_gateway import (
    ApprovalRequired, RiskLevel, ToolArgumentError, ToolExecutionTimeout,
    ToolGateway, ToolResultError, ToolSpec, UnknownToolError,
)


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=100)


class EmptyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


@pytest.mark.asyncio
async def test_read_only_tool_runs_after_typed_argument_validation():
    gateway = ToolGateway()

    async def handler(args):
        return {"found": args["query"]}

    gateway.register(
        ToolSpec(name="search", description="Search public information", risk=RiskLevel.READ_ONLY),
        SearchArguments,
        handler,
    )
    assert await gateway.invoke("search", {"query": "TIGER AI"}) == {"found": "TIGER AI"}


@pytest.mark.asyncio
async def test_invalid_or_unknown_arguments_never_reach_tool_handler():
    gateway = ToolGateway()
    calls = 0

    async def handler(args):
        nonlocal calls
        calls += 1
        return {"ok": True}

    gateway.register(
        ToolSpec(name="search", description="Search", risk=RiskLevel.READ_ONLY),
        SearchArguments,
        handler,
    )
    with pytest.raises(ToolArgumentError, match="schema validation"):
        await gateway.invoke("search", {"query": "x"})
    with pytest.raises(ToolArgumentError, match="unknown fields"):
        await gateway.invoke("search", {"query": "valid", "unexpected": "field"})
    assert calls == 0


@pytest.mark.asyncio
async def test_high_impact_tool_requires_explicit_approval():
    gateway = ToolGateway()

    async def handler(args):
        return {"done": True}

    gateway.register(
        ToolSpec(name="deploy", description="Deploy a service", risk=RiskLevel.HIGH_IMPACT),
        EmptyArguments,
        handler,
    )
    with pytest.raises(ApprovalRequired):
        await gateway.invoke("deploy", {})
    assert await gateway.invoke("deploy", {}, approved=True) == {"done": True}


@pytest.mark.asyncio
async def test_plan_approval_flag_cannot_be_ignored_by_gateway():
    gateway = ToolGateway()

    async def handler(args):
        return {"done": True}

    gateway.register(
        ToolSpec(name="publish", description="Publish content", risk=RiskLevel.REVERSIBLE),
        EmptyArguments,
        handler,
    )
    with pytest.raises(ApprovalRequired):
        await gateway.invoke("publish", {}, step_requires_approval=True)


@pytest.mark.asyncio
async def test_tool_timeout_is_enforced():
    gateway = ToolGateway()

    async def slow_handler(args):
        await asyncio.sleep(1.1)
        return {"ok": True}

    gateway.register(
        ToolSpec(name="slow", description="Slow tool", risk=RiskLevel.READ_ONLY, timeout_seconds=1),
        EmptyArguments,
        slow_handler,
    )
    with pytest.raises(ToolExecutionTimeout, match="execution timeout"):
        await gateway.invoke("slow", {})


@pytest.mark.asyncio
async def test_tool_result_must_be_json_and_within_size_limit():
    gateway = ToolGateway()

    async def large_handler(args):
        return {"text": "x" * 100}

    gateway.register(
        ToolSpec(name="large", description="Large output", risk=RiskLevel.READ_ONLY, max_result_bytes=20),
        EmptyArguments,
        large_handler,
    )
    with pytest.raises(ToolResultError, match="size limit"):
        await gateway.invoke("large", {})

    async def invalid_handler(args):
        return {"not_json": object()}

    gateway.register(
        ToolSpec(name="invalid", description="Invalid output", risk=RiskLevel.READ_ONLY),
        EmptyArguments,
        invalid_handler,
    )
    with pytest.raises(ToolResultError, match="non-JSON"):
        await gateway.invoke("invalid", {})


@pytest.mark.asyncio
async def test_unknown_tool_is_never_dispatched():
    gateway = ToolGateway()
    with pytest.raises(UnknownToolError):
        await gateway.invoke("unregistered", {})

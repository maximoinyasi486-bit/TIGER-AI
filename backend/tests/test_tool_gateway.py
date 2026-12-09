import pytest

from backend.app.tool_gateway import (
    ApprovalRequired, RiskLevel, ToolGateway, ToolSpec, UnknownToolError,
)


@pytest.mark.asyncio
async def test_read_only_tool_can_run_without_approval():
    gateway = ToolGateway()

    async def handler(args):
        return {"found": args["query"]}

    gateway.register(ToolSpec(
        name="search", description="Search public information", risk=RiskLevel.READ_ONLY,
    ), handler)
    assert await gateway.invoke("search", {"query": "TIGER AI"}) == {"found": "TIGER AI"}


@pytest.mark.asyncio
async def test_high_impact_tool_requires_explicit_approval():
    gateway = ToolGateway()

    async def handler(args):
        return {"done": True}

    gateway.register(ToolSpec(
        name="deploy", description="Deploy a service", risk=RiskLevel.HIGH_IMPACT,
    ), handler)
    with pytest.raises(ApprovalRequired):
        await gateway.invoke("deploy", {})
    assert await gateway.invoke("deploy", {}, approved=True) == {"done": True}


@pytest.mark.asyncio
async def test_unknown_tool_is_never_dispatched():
    gateway = ToolGateway()
    with pytest.raises(UnknownToolError):
        await gateway.invoke("unregistered", {})

import pytest

from backend.app.browser import BrowserSessionRegistry, register_browser_tool
from backend.app.research import ResearchSource
from backend.app.tool_gateway import ToolArgumentError, ToolGateway


class FakeFetcher:
    def __init__(self):
        self.urls = []

    async def fetch(self, url):
        self.urls.append(url)
        return ResearchSource(
            source_id="a" * 16,
            url=url,
            title="Example page",
            content="Page text is untrusted.",
            content_sha256="b" * 64,
            retrieved_at="2026-12-09T00:00:00+00:00",
            citation="[aaaaaaaaaaaaaaaa]",
        )


@pytest.mark.asyncio
async def test_browser_sessions_are_isolated_by_task_and_return_untrusted_page():
    fetcher = FakeFetcher()
    gateway = ToolGateway()
    registry = register_browser_tool(gateway, fetcher)

    first = await gateway.invoke(
        "browser.open_page",
        {"url": "https://docs.example.org/one"},
        context={"task_id": "task-one"},
    )
    second = await gateway.invoke(
        "browser.open_page",
        {"url": "https://docs.example.org/two"},
        context={"task_id": "task-one"},
    )
    other_task = await gateway.invoke(
        "browser.open_page",
        {"url": "https://docs.example.org/three"},
        context={"task_id": "task-two"},
    )

    assert first["session_id"] == second["session_id"]
    assert first["session_id"] != other_task["session_id"]
    assert first["history_count"] == 1
    assert second["history_count"] == 2
    assert other_task["history_count"] == 1
    assert second["history"] == [
        {"url": "https://docs.example.org/one", "title": "Example page"},
        {"url": "https://docs.example.org/two", "title": "Example page"},
    ]
    assert second["page"]["content_is_untrusted"] is True
    assert second["browser_mode"] == "read_only_no_javascript_no_cookies"
    assert "cookies" not in second["page"]
    assert len(fetcher.urls) == 3


@pytest.mark.asyncio
async def test_browser_tool_requires_trusted_task_context():
    gateway = ToolGateway()
    register_browser_tool(gateway, FakeFetcher())

    with pytest.raises(ValueError, match="trusted task identity"):
        await gateway.invoke(
            "browser.open_page",
            {"url": "https://docs.example.org/"},
            context={},
        )


@pytest.mark.asyncio
async def test_browser_tool_rejects_unknown_arguments():
    gateway = ToolGateway()
    register_browser_tool(gateway, FakeFetcher())

    with pytest.raises(ToolArgumentError):
        await gateway.invoke(
            "browser.open_page",
            {"url": "https://docs.example.org/", "javascript": "alert(1)"},
            context={"task_id": "task-one"},
        )


@pytest.mark.asyncio
async def test_browser_session_history_is_bounded():
    registry = BrowserSessionRegistry(max_history=2)
    await registry.record("task", "https://example.org/1", "one")
    await registry.record("task", "https://example.org/2", "two")
    result = await registry.record("task", "https://example.org/3", "three")

    assert result["history_count"] == 2
    assert [item["title"] for item in result["history"]] == ["two", "three"]

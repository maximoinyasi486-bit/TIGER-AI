"""Isolated, read-only browser sessions backed by the strict research egress fetcher.

This is a safe browser foundation, not a JavaScript-capable interactive browser.
Each task receives an isolated in-memory navigation history. No cookies,
authentication state, local storage, downloads, scripts or cross-task state are
shared or persisted.
"""
from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .research import ResearchFetchError, ResearchFetcher
from .tool_gateway import RiskLevel, ToolGateway, ToolSpec


class BrowserOpenArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=9, max_length=2048)


class BrowserSessionRegistry:
    """Task-isolated navigation metadata; page content is never retained."""

    def __init__(self, *, max_history: int = 20) -> None:
        if not 1 <= max_history <= 100:
            raise ValueError("max_history must be between 1 and 100")
        self.max_history = max_history
        self._sessions: dict[str, list[dict[str, str]]] = {}
        self._lock = asyncio.Lock()

    async def record(self, task_id: str, url: str, title: str) -> dict[str, Any]:
        if not task_id or len(task_id) > 128:
            raise ValueError("Trusted task identity is required")
        session_id = hashlib.sha256(("tiger-browser:" + task_id).encode()).hexdigest()[:24]
        entry = {"url": url, "title": title[:200]}
        async with self._lock:
            history = self._sessions.setdefault(task_id, [])
            history.append(entry)
            del history[:-self.max_history]
            return {
                "session_id": session_id,
                "history_count": len(history),
                "history": [dict(item) for item in history],
            }


def register_browser_tool(
    gateway: ToolGateway,
    fetcher: ResearchFetcher,
    registry: BrowserSessionRegistry | None = None,
) -> BrowserSessionRegistry:
    """Register a task-scoped read-only page navigation tool."""
    sessions = registry or BrowserSessionRegistry()

    async def open_page(arguments: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        task_id = context.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("Browser navigation requires trusted task identity")
        source = await fetcher.fetch(arguments["url"])
        session = await sessions.record(task_id, source.url, source.title)
        return {
            **session,
            "page": {
                "url": source.url,
                "title": source.title[:200],
                "text": source.content[:6000],
                "citation": source.citation,
                "content_sha256": source.content_sha256,
                "retrieved_at": source.retrieved_at,
                "content_is_untrusted": True,
            },
            "browser_mode": "read_only_no_javascript_no_cookies",
        }

    gateway.register(
        ToolSpec(
            name="browser.open_page",
            description="Open an allowlisted HTTPS page in an isolated read-only task session; scripts, cookies and downloads are disabled",
            risk=RiskLevel.READ_ONLY,
            timeout_seconds=20,
            max_result_bytes=12_000,
        ),
        BrowserOpenArguments,
        open_page,
        contextual=True,
    )
    return sessions

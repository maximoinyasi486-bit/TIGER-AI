import httpx
import pytest

from backend.app.research import (
    MAX_RESPONSE_BYTES,
    ProxyResearchFetcher,
    ResearchAgent,
    ResearchConfigurationError,
    ResearchFetchError,
    ResearchSource,
    register_research_tool,
    research_fetcher_from_env,
    validate_research_url,
)
from backend.app.tool_gateway import ToolArgumentError, ToolGateway


def test_url_validation_requires_exact_allowlisted_https_host():
    allowed = {"example.org"}
    assert validate_research_url("https://example.org/a#part", allowed) == "https://example.org/a"
    for url in (
        "http://example.org",
        "https://user:pass@example.org/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://localhost/",
        "https://sub.example.org/",
        "https://example.org:8443/",
        "file:///etc/passwd",
    ):
        with pytest.raises(ResearchFetchError):
            validate_research_url(url, allowed)


def test_proxy_configuration_is_mandatory_and_allowlist_nonempty():
    with pytest.raises(ResearchConfigurationError):
        ProxyResearchFetcher("http://proxy.example", {"example.org"})
    with pytest.raises(ResearchConfigurationError):
        ProxyResearchFetcher("https://proxy.example", set())


def test_environment_configuration_fails_closed(monkeypatch):
    monkeypatch.delenv("TIGER_AI_RESEARCH_PROXY_URL", raising=False)
    monkeypatch.delenv("TIGER_AI_RESEARCH_ALLOWED_DOMAINS", raising=False)
    assert research_fetcher_from_env() is None
    monkeypatch.setenv("TIGER_AI_RESEARCH_PROXY_URL", "https://proxy.example")
    with pytest.raises(ResearchConfigurationError):
        research_fetcher_from_env()


@pytest.mark.asyncio
async def test_fetch_extracts_html_title_text_and_stable_citation_without_scripts():
    async def handler(request):
        assert request.url.host == "example.org"
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><head><title>Example Source</title><script>ignore this</script></head><body><h1>Evidence</h1><p>Useful text.</p><iframe>bad</iframe></body></html>",
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    source = await fetcher.fetch("https://example.org/article")
    await client.aclose()
    assert source.title == "Example Source"
    assert "Evidence Useful text." in source.content
    assert "\\n" not in source.content
    assert "ignore this" not in source.content
    assert "bad" not in source.content
    assert source.citation == f"[{source.source_id}]"
    assert len(source.content_sha256) == 64


@pytest.mark.asyncio
async def test_fetch_rejects_redirects_and_non_html_content():
    async def redirect(_request):
        return httpx.Response(302, headers={"location": "https://other.example/"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(redirect))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="redirects are blocked"):
        await fetcher.fetch("https://example.org/redirect")
    await client.aclose()

    async def binary(_request):
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    client = httpx.AsyncClient(transport=httpx.MockTransport(binary))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="Only HTML"):
        await fetcher.fetch("https://example.org/file")
    await client.aclose()


@pytest.mark.asyncio
async def test_fetch_enforces_declared_and_streamed_size_limits():
    async def too_large(_request):
        return httpx.Response(200, headers={"content-type": "text/plain", "content-length": str(MAX_RESPONSE_BYTES + 1)}, content=b"x")

    client = httpx.AsyncClient(transport=httpx.MockTransport(too_large))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="size limit"):
        await fetcher.fetch("https://example.org/large")
    await client.aclose()

    async def streamed(_request):
        return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"x" * (MAX_RESPONSE_BYTES + 1))

    client = httpx.AsyncClient(transport=httpx.MockTransport(streamed))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="size limit"):
        await fetcher.fetch("https://example.org/stream")
    await client.aclose()


@pytest.mark.asyncio
async def test_research_agent_bounds_sources_and_deduplicates():
    class FakeFetcher:
        def __init__(self):
            self.calls = []

        async def fetch(self, url):
            self.calls.append(url)
            return ResearchSource(
                source_id=url, url=url, title=url, content="evidence",
                content_sha256="a" * 64, retrieved_at="2026-12-09T00:00:00+00:00",
                citation=f"[{url}]",
            )

    fetcher = FakeFetcher()
    agent = ResearchAgent(fetcher)
    assert len(await agent.research(["https://a", "https://a"])) == 1
    assert fetcher.calls == ["https://a"]
    with pytest.raises(ResearchFetchError, match="between 1 and"):
        await agent.research([])


@pytest.mark.asyncio
async def test_research_tool_is_registered_as_typed_read_only_gateway_tool():
    async def handler(_request):
        return httpx.Response(200, headers={"content-type": "text/plain"}, text="source body")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    gateway = ToolGateway()
    register_research_tool(gateway, fetcher)
    specs = {spec.name: spec for spec in gateway.describe()}
    assert "research.fetch_page" in specs
    result = await gateway.invoke("research.fetch_page", {"url": "https://example.org/report"})
    assert result["content"] == "source body"
    assert result["content_is_untrusted"] is True
    await client.aclose()


@pytest.mark.asyncio
async def test_evidence_dossier_compiles_sources_only_from_completed_steps():
    source = ResearchSource(
        source_id="source-1", url="https://example.org/a", title="Example",
        content="evidence " * 500, content_sha256="c" * 64,
        retrieved_at="2026-12-09T00:00:00+00:00", citation="[source-1]",
    )
    gateway = ToolGateway()
    register_research_tool(gateway, type("NoFetch", (), {"fetch": None})())
    result = await gateway.invoke(
        "research.build_evidence_dossier",
        {"step_ids": ["step-a"]},
        context={
            "completed_step_ids": ["step-a"],
            "allowed_dependency_step_ids": ["step-a"],
            "step_results": {"step-a": {"sources": [source.model_dump(mode="json")]}},
        },
    )
    assert result["source_count"] == 1
    assert result["sources"][0]["content_excerpt"] == source.content[:1200]
    assert result["sources"][0]["content_truncated"] is True
    assert result["citation_index"][0]["citation"] == "[source-1]"
    assert result["content_is_untrusted"] is True
    assert result["synthesis_performed"] is False


@pytest.mark.asyncio
async def test_evidence_dossier_rejects_uncompleted_or_non_research_steps():
    gateway = ToolGateway()
    register_research_tool(gateway, type("NoFetch", (), {"fetch": None})())
    with pytest.raises(ResearchFetchError, match="completed, declared dependency"):
        await gateway.invoke(
            "research.build_evidence_dossier",
            {"step_ids": ["not-done"]},
            context={"completed_step_ids": [], "allowed_dependency_step_ids": [], "step_results": {}},
        )
    with pytest.raises(ResearchFetchError, match="did not return"):
        await gateway.invoke(
            "research.build_evidence_dossier",
            {"step_ids": ["done"]},
            context={"completed_step_ids": ["done"], "allowed_dependency_step_ids": ["done"], "step_results": {"done": {"summary": "no sources"}}},
        )


@pytest.mark.asyncio
async def test_collect_sources_truncates_unicode_results_to_checkpoint_safe_size():
    class LargeFetcher:
        async def fetch(self, url):
            return ResearchSource(
                source_id=url, url=url, title="Unicode source", content="🌍" * 12_000,
                content_sha256="d" * 64, retrieved_at="2026-12-09T00:00:00+00:00",
                citation=f"[{url}]",
            )

    gateway = ToolGateway()
    register_research_tool(gateway, LargeFetcher())
    result = await gateway.invoke(
        "research.collect_sources",
        {"urls": [f"https://source-{i}.example" for i in range(5)]},
    )
    import json
    encoded = json.dumps(result, ensure_ascii=False).encode("utf-8")
    assert result["source_count"] == 5
    assert len(encoded) < 52_000
    assert all(len(source["content"]) == 1400 for source in result["sources"])
    assert all(source["content_truncated"] is True for source in result["sources"])


@pytest.mark.asyncio
async def test_fetch_page_truncates_long_unicode_text_with_full_source_hash():
    class LargeFetcher:
        async def fetch(self, url):
            return ResearchSource(
                source_id="large", url=url, title="Unicode", content="🌍" * 12_000,
                content_sha256="e" * 64, retrieved_at="2026-12-09T00:00:00+00:00",
                citation="[large]",
            )

    gateway = ToolGateway()
    register_research_tool(gateway, LargeFetcher())
    result = await gateway.invoke("research.fetch_page", {"url": "https://example.org/large"})
    assert len(result["content"]) == 3500
    assert result["content_truncated"] is True
    assert result["content_sha256"] == "e" * 64


@pytest.mark.asyncio
async def test_evidence_dossier_rejects_completed_step_not_declared_as_dependency():
    gateway = ToolGateway()
    register_research_tool(gateway, type("NoFetch", (), {"fetch": None})())
    with pytest.raises(ResearchFetchError, match="declared dependency"):
        await gateway.invoke(
            "research.build_evidence_dossier",
            {"step_ids": ["completed-but-unrelated"]},
            context={
                "completed_step_ids": ["completed-but-unrelated"],
                "allowed_dependency_step_ids": [],
                "step_results": {"completed-but-unrelated": {"sources": []}},
            },
        )

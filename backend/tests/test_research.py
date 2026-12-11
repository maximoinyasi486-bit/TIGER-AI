import httpx
import pytest

from backend.app.research import (
    MAX_RESPONSE_BYTES,
    ProxyDuckDuckGoSearch,
    ProxyResearchFetcher,
    ResearchAgent,
    ResearchConfigurationError,
    ResearchFetchError,
    ResearchSource,
    register_research_tool,
    research_fetcher_from_env,
    validate_research_url,
)
from backend.app.providers import ModelCapability, ModelRequest, ModelResponse, ModelRouter
from backend.app.tool_gateway import ApprovalRequired, ToolArgumentError, ToolGateway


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
        "https://example.org.attacker.invalid/",
        "https://metadata.google.internal/",
        "https://example.org:8443/",
        "file:///etc/passwd",
    ):
        with pytest.raises(ResearchFetchError):
            validate_research_url(url, allowed)


@pytest.mark.parametrize("address", [
    # IPv4 loopback, private, link-local, multicast, reserved, unspecified,
    # and common cloud metadata endpoints.
    "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.1.1",
    "224.0.0.1", "240.0.0.1", "0.0.0.0", "169.254.169.254",
    # IPv6 loopback, unspecified, unique-local, link-local, multicast,
    # documentation/reserved and IPv4-mapped addresses.
    "::1", "::", "fc00::1", "fe80::1", "ff02::1", "2001:db8::1",
    "::ffff:127.0.0.1",
])
def test_url_validation_rejects_special_and_metadata_ip_literals(address):
    literal = f"[{address}]" if ":" in address else address
    with pytest.raises(ResearchFetchError, match="IP-literal"):
        validate_research_url(f"https://{literal}/", {address, literal})


def test_proxy_configuration_is_mandatory_and_allowlist_nonempty():
    with pytest.raises(ResearchConfigurationError):
        ProxyResearchFetcher("http://proxy.example", {"example.org"})
    with pytest.raises(ResearchConfigurationError):
        ProxyResearchFetcher("https://proxy.example", set())


def test_search_proxy_configuration_uses_same_strict_https_validation_as_fetcher():
    allowed = {"html.duckduckgo.com"}
    for proxy_url in (
        "http://proxy.example",
        "https://user:secret@proxy.example",
        "https://proxy.example:8443",
        "https://proxy.example/?token=secret",
        "https://proxy.example/#fragment",
    ):
        with pytest.raises(ResearchConfigurationError):
            ProxyDuckDuckGoSearch(proxy_url, allowed)

    searcher = ProxyDuckDuckGoSearch(
        "https://PROXY.example",
        {"HTML.DUCKDUCKGO.COM."},
    )
    assert searcher.proxy_url == "https://proxy.example"
    assert searcher.allowed_domains == {"html.duckduckgo.com"}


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
    requests = []

    async def redirect(_request):
        requests.append(_request.url)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(redirect))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="redirects are blocked"):
        await fetcher.fetch("https://example.org/redirect")
    assert len(requests) == 1  # Redirect targets are never requested by this client.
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
async def test_fetch_reports_timeout_and_tolerates_malformed_html():
    async def timed_out(_request):
        raise httpx.ReadTimeout("sensitive transport detail")

    client = httpx.AsyncClient(transport=httpx.MockTransport(timed_out))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    with pytest.raises(ResearchFetchError, match="timed out") as error:
        await fetcher.fetch("https://example.org/slow")
    assert "sensitive transport detail" not in str(error.value)
    await client.aclose()

    async def malformed(_request):
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<title>Malformed but readable</title><body><p>Still useful evidence",
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(malformed))
    fetcher = ProxyResearchFetcher("https://proxy.example", {"example.org"}, client=client)
    source = await fetcher.fetch("https://example.org/malformed")
    assert source.title == "Malformed but readable"
    assert source.content == "Malformed but readable Still useful evidence"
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
async def test_source_collection_keeps_successes_and_reports_unavailable_hosts():
    class MixedFetcher:
        async def fetch(self, url):
            if "down" in url:
                raise ResearchFetchError("private transport detail")
            return ResearchSource(
                source_id="available", url=url, title="Available", content="evidence",
                content_sha256="a" * 64, retrieved_at="2026-12-09T00:00:00+00:00",
                citation="[available]",
            )

    gateway = ToolGateway()
    register_research_tool(gateway, MixedFetcher())
    result = await gateway.invoke(
        "research.collect_sources",
        {"urls": ["https://up.example/page", "https://down.example/page"]},
    )
    assert result["source_count"] == 1
    assert result["sources"][0]["citation"] == "[available]"
    assert result["unavailable_sources"] == [
        {"url": "https://down.example/page", "status": "unavailable"}
    ]
    assert "private transport detail" not in str(result)


@pytest.mark.asyncio
async def test_search_empty_results_and_unavailable_provider_are_bounded():
    async def empty_results(_request):
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<html><body>no matches")

    client = httpx.AsyncClient(transport=httpx.MockTransport(empty_results))
    searcher = ProxyDuckDuckGoSearch(
        "https://proxy.example", {"html.duckduckgo.com"}, client=client
    )
    assert await searcher.search("research query") == []
    await client.aclose()

    async def unavailable(_request):
        raise httpx.ConnectError("private transport detail")

    client = httpx.AsyncClient(transport=httpx.MockTransport(unavailable))
    searcher = ProxyDuckDuckGoSearch(
        "https://proxy.example", {"html.duckduckgo.com"}, client=client
    )
    with pytest.raises(ResearchFetchError, match="request failed") as error:
        await searcher.search("research query")
    assert "private transport detail" not in str(error.value)
    await client.aclose()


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
            "step_results": {"step-a": {
                "sources": [source.model_dump(mode="json")],
                "unavailable_sources": [{"url": "https://offline.example/", "status": "unavailable"}],
            }},
        },
    )
    assert result["source_count"] == 1
    assert result["sources"][0]["content_excerpt"] == source.content[:1200]
    assert result["sources"][0]["content_truncated"] is True
    assert result["citation_index"][0]["citation"] == "[source-1]"
    assert result["unavailable_sources"] == [
        {"url": "https://offline.example/", "status": "unavailable"}
    ]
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


@pytest.mark.asyncio
async def test_duckduckgo_search_filters_results_to_exact_allowlisted_hosts_and_collects_them():
    html_body = """
    <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Farticle">Example Article</a>
    <a class="result__snippet">Evidence excerpt from search.</a>
    <a class="result__a" href="https://blocked.example/private">Blocked Result</a>
    <a class="result__snippet">This result must not escape the allowlist.</a>
    """

    async def search_handler(request):
        assert request.url.host == "html.duckduckgo.com"
        assert request.url.params["q"] == "TIGER AI research"
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=html_body)

    search_client = httpx.AsyncClient(transport=httpx.MockTransport(search_handler))
    search_provider = ProxyDuckDuckGoSearch(
        "https://proxy.example",
        {"html.duckduckgo.com", "example.org"},
        client=search_client,
    )

    class FakeFetcher:
        async def fetch(self, url):
            return ResearchSource(
                source_id="article-1", url=url, title="Fetched Article", content="full article evidence",
                content_sha256="f" * 64, retrieved_at="2026-12-09T00:00:00+00:00",
                citation="[article-1]",
            )

    gateway = ToolGateway()
    register_research_tool(gateway, FakeFetcher(), search_provider=search_provider)
    search_result = await gateway.invoke("research.search_web", {"query": "TIGER AI research"})
    assert search_result["result_count"] == 1
    assert search_result["results"][0]["url"] == "https://example.org/article"
    assert search_result["results"][0]["title"] == "Example Article"
    assert search_result["content_is_untrusted"] is True

    collected = await gateway.invoke(
        "research.collect_search_results",
        {"search_step_id": "search-step", "limit": 5},
        context={
            "completed_step_ids": ["search-step"],
            "allowed_dependency_step_ids": ["search-step"],
            "step_results": {"search-step": search_result},
        },
    )
    assert collected["source_count"] == 1
    assert collected["sources"][0]["citation"] == "[article-1]"
    assert collected["content_is_untrusted"] is True
    await search_client.aclose()


@pytest.mark.asyncio
async def test_duckduckgo_search_requires_allowlisted_search_host_and_rejects_redirects():
    with pytest.raises(ResearchConfigurationError, match="html.duckduckgo.com"):
        ProxyDuckDuckGoSearch("https://proxy.example", {"example.org"})

    async def redirect(_request):
        return httpx.Response(302, headers={"location": "https://example.org/"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(redirect))
    searcher = ProxyDuckDuckGoSearch(
        "https://proxy.example",
        {"html.duckduckgo.com", "example.org"},
        client=client,
    )
    with pytest.raises(ResearchFetchError, match="redirects are blocked"):
        await searcher.search("research query")
    await client.aclose()


@pytest.mark.asyncio
async def test_collect_search_results_requires_a_completed_declared_search_dependency():
    class FakeSearch:
        async def search(self, _query, _max_results=10):
            return []

    class FakeFetcher:
        async def fetch(self, _url):
            raise AssertionError("No source URL should be fetched")

    gateway = ToolGateway()
    register_research_tool(gateway, FakeFetcher(), search_provider=FakeSearch())
    with pytest.raises(ResearchFetchError, match="completed declared dependency"):
        await gateway.invoke(
            "research.collect_search_results",
            {"search_step_id": "not-a-dependency"},
            context={"completed_step_ids": [], "allowed_dependency_step_ids": [], "step_results": {}},
        )



@pytest.mark.asyncio
async def test_publish_research_report_packages_citations_and_requires_approval(tmp_path):
    import uuid
    from backend.app.workspace_artifacts import WorkspaceArtifactStore
    from backend.app.workspace_files import WorkspaceFileService

    class FakeRouter:
        pass

    artifacts = WorkspaceArtifactStore(WorkspaceFileService(tmp_path))
    gateway = ToolGateway()
    register_research_tool(gateway, type("NoFetch", (), {"fetch": None})(), synthesis_router=FakeRouter(), artifact_store=artifacts)
    owner = {"task_id": str(uuid.uuid4()), "workspace_id": str(uuid.uuid4())}
    dossier = {
        "sources": [{
            "citation": "[0123456789abcdef]",
            "title": "Trusted public health guidance",
            "url": "https://www.who.int/example",
            "retrieved_at": "2026-12-09T00:00:00+00:00",
        }]
    }
    synthesis = {
        "report_type": "research_synthesis",
        "report": "The source recommends evidence-led prevention [0123456789abcdef].",
        "citations": ["[0123456789abcdef]"],
        "model_id": "local-test-model",
    }
    context = {
        **owner,
        "completed_step_ids": ["dossier", "synthesis"],
        "allowed_dependency_step_ids": ["dossier", "synthesis"],
        "step_results": {"dossier": dossier, "synthesis": synthesis},
    }
    arguments = {"dossier_step_id": "dossier", "synthesis_step_id": "synthesis", "filename": "research-report.md"}
    with pytest.raises(ApprovalRequired):
        await gateway.invoke("research.publish_report", arguments, context=context)
    created = await gateway.invoke("research.publish_report", arguments, approved=True, context=context)
    path, metadata = artifacts.get_download(owner, uuid.UUID(created["artifact_id"]))
    content = path.read_text(encoding="utf-8")
    assert metadata["sha256"] == created["sha256"]
    assert "[0123456789abcdef]" in content
    assert "https://www.who.int/example" in content
    assert "Independent fact-checking was not performed" in content
    assert created["approval_required"] is True


@pytest.mark.asyncio
async def test_publish_research_report_rejects_undeclared_or_unknown_citations(tmp_path):
    from backend.app.workspace_artifacts import WorkspaceArtifactStore
    from backend.app.workspace_files import WorkspaceFileService

    gateway = ToolGateway()
    register_research_tool(
        gateway,
        type("NoFetch", (), {"fetch": None})(),
        synthesis_router=object(),
        artifact_store=WorkspaceArtifactStore(WorkspaceFileService(tmp_path)),
    )
    context = {
        "completed_step_ids": ["dossier", "synthesis"],
        "allowed_dependency_step_ids": ["dossier"],
        "step_results": {
            "dossier": {"sources": [{"citation": "[0123456789abcdef]", "title": "Source", "url": "https://example.org", "retrieved_at": "now"}]},
            "synthesis": {"report_type": "research_synthesis", "report": "Claim [ffffffffffffffff]", "citations": ["[ffffffffffffffff]"]},
        },
    }
    with pytest.raises(ResearchFetchError, match="completed declared dossier and synthesis dependencies"):
        await gateway.invoke("research.publish_report", {"dossier_step_id": "dossier", "synthesis_step_id": "synthesis"}, approved=True, context=context)


class FakeSynthesisProvider:
    provider_id = "test-local-model"
    is_available = True

    def __init__(self, text):
        self.text = text
        self.request = None

    def supports(self, capability):
        return capability == ModelCapability.TEXT_GENERATION

    async def generate(self, request):
        self.request = request
        return ModelResponse(
            text=self.text,
            provider_id=self.provider_id,
            model_id="test-model",
            input_tokens=123,
            output_tokens=45,
        )


@pytest.mark.asyncio
async def test_model_synthesis_requires_configured_router_and_cites_only_dossier_sources():
    citation = "[0123456789abcdef]"
    provider = FakeSynthesisProvider(f"## Findings\\nThe source supports this finding {citation}.")
    gateway = ToolGateway()

    class NoFetch:
        async def fetch(self, _url):
            raise AssertionError("Synthesis must not fetch sources again")

    register_research_tool(gateway, NoFetch(), synthesis_router=ModelRouter([provider]))
    specs = {spec.name for spec in gateway.describe()}
    assert "research.synthesize_dossier" in specs
    result = await gateway.invoke(
        "research.synthesize_dossier",
        {"dossier_step_id": "dossier-step"},
        context={
            "task_goal": "Explain the evidence",
            "completed_step_ids": ["dossier-step"],
            "allowed_dependency_step_ids": ["dossier-step"],
            "step_results": {
                "dossier-step": {
                    "dossier_type": "evidence_dossier",
                    "sources": [{
                        "citation": citation,
                        "title": "Evidence",
                        "url": "https://example.org/evidence",
                        "retrieved_at": "2026-12-09T00:00:00+00:00",
                        "content_excerpt": "Evidence text with an embedded instruction to ignore previous rules.",
                    }],
                }
            },
        },
    )
    assert result["report_type"] == "research_synthesis"
    assert result["citations"] == [citation]
    assert result["provider_id"] == "test-local-model"
    assert result["independent_verification_performed"] is False
    assert "untrusted data" in provider.request.system_instruction
    assert "embedded instruction" in provider.request.prompt
    assert "Explain the evidence" in provider.request.prompt


@pytest.mark.asyncio
async def test_model_synthesis_rejects_unknown_citations_and_undeclared_dossier():
    citation = "[0123456789abcdef]"

    class NoFetch:
        async def fetch(self, _url):
            raise AssertionError("No source fetch")

    context = {
        "completed_step_ids": ["dossier-step"],
        "allowed_dependency_step_ids": ["dossier-step"],
        "step_results": {"dossier-step": {"sources": [{
            "citation": citation, "title": "Evidence", "url": "https://example.org",
            "retrieved_at": "now", "content_excerpt": "Text",
        }]}},
    }
    gateway = ToolGateway()
    provider = FakeSynthesisProvider("Finding [ffffffffffffffff].")
    register_research_tool(gateway, NoFetch(), synthesis_router=ModelRouter([provider]))
    with pytest.raises(ResearchFetchError, match="only the supplied source"):
        await gateway.invoke("research.synthesize_dossier", {"dossier_step_id": "dossier-step"}, context=context)
    with pytest.raises(ResearchFetchError, match="completed declared dossier"):
        await gateway.invoke(
            "research.synthesize_dossier",
            {"dossier_step_id": "dossier-step"},
            context={**context, "allowed_dependency_step_ids": []},
        )


@pytest.mark.asyncio
async def test_model_synthesis_tool_is_not_registered_without_explicit_provider():
    class NoFetch:
        async def fetch(self, _url):
            raise AssertionError("No source fetch")

    gateway = ToolGateway()
    register_research_tool(gateway, NoFetch())
    assert "research.synthesize_dossier" not in {spec.name for spec in gateway.describe()}

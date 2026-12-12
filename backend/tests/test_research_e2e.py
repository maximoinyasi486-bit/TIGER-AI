"""Deterministic local end-to-end coverage for authenticated research delivery."""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.planning import PlanStep, TaskPlan
from backend.app.providers import ModelCapability, ModelResponse, ModelRouter
from backend.app.research import ProxyResearchFetcher, ResearchFetchError, register_research_tool
from backend.app.supervisor import create_plan_task_executor
from backend.app.task_store import SQLiteTaskStore
from backend.app.tool_gateway import ToolGateway
from backend.app.worker import TaskWorker


class DeterministicResearchModel:
    provider_id = "local-deterministic-test"
    is_available = True

    def __init__(self, citation: str):
        self.citation = citation

    def supports(self, capability):
        return capability == ModelCapability.TEXT_GENERATION

    async def generate(self, _request):
        return ModelResponse(
            text=f"## Findings\nThe collected local evidence supports this result {self.citation}.",
            provider_id=self.provider_id,
            model_id="deterministic-test-model",
            input_tokens=10,
            output_tokens=12,
        )


def test_authenticated_local_research_task_pauses_approves_and_delivers_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.setenv("TIGER_AI_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("TIGER_AI_ENABLE_WORKER", "false")
    store_path = tmp_path / "research-e2e.sqlite3"
    store = SQLiteTaskStore(store_path)
    app.state.task_store = store
    for name in ("tool_gateway", "artifact_store", "workspace_files", "worker", "worker_task", "worker_stop"):
        if hasattr(app.state, name):
            delattr(app.state, name)

    response_map = {
        "source-one.example": ("First local source", "The first deterministic evidence text."),
        "source-two.example": ("Second local source", "The second deterministic evidence text."),
    }

    async def local_source(request):
        record = response_map.get(request.url.host)
        if record is None:
            raise httpx.ConnectError("simulated unavailable source")
        title, body = record
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=f"<title>{title}</title><p>{body}</p>",
        )

    client_transport = httpx.AsyncClient(transport=httpx.MockTransport(local_source))
    fetcher = ProxyResearchFetcher(
        "https://proxy.invalid",
        {"source-one.example", "source-two.example", "offline.example"},
        client=client_transport,
    )
    # Citation IDs are derived from normalized URL and fetched text, so they
    # are deterministic for this test transport.
    source_content = "First local source The first deterministic evidence text."
    content_digest = hashlib.sha256(source_content.encode()).hexdigest()
    citation_seed = "https://source-one.example/first" + content_digest
    citation = f"[{hashlib.sha256(citation_seed.encode()).hexdigest()[:16]}]"

    gateway = ToolGateway()
    from backend.app.workspace_files import WorkspaceFileService
    from backend.app.workspace_artifacts import WorkspaceArtifactStore

    files = WorkspaceFileService(str(tmp_path / "workspaces"))
    artifacts = WorkspaceArtifactStore(files)
    register_research_tool(
        gateway,
        fetcher,
        synthesis_router=ModelRouter([DeterministicResearchModel(citation)]),
        artifact_store=artifacts,
    )
    app.state.tool_gateway = gateway
    app.state.artifact_store = artifacts
    app.state.workspace_files = files

    try:
        with TestClient(app) as client:
            first = client.post("/auth/register", json={
                "email": "research-owner@example.com", "password": "correct-horse-battery-staple",
            })
            second = client.post("/auth/register", json={
                "email": "research-other@example.com", "password": "correct-horse-battery-staple",
            })
            assert first.status_code == second.status_code == 201
            owner_headers = {"Authorization": "Bearer " + first.json()["access_token"]}
            other_headers = {"Authorization": "Bearer " + second.json()["access_token"]}

            task_response = client.post("/tasks", headers=owner_headers, json={
                "goal": "Collect two local evidence sources and publish a cited report",
            })
            assert task_response.status_code == 201
            task = task_response.json()
            task_id = UUID(task["task_id"])
            owner_id, workspace_id = UUID(task["owner_id"]), UUID(task["workspace_id"])

            collect_id, dossier_id, synthesis_id, publish_id = (uuid4() for _ in range(4))
            plan = TaskPlan(
                task_id=task_id,
                summary="Collect and publish a deterministic local research report",
                steps=(
                    PlanStep(
                        step_id=collect_id, title="Collect sources", objective="Fetch the three configured local test URLs",
                        tool_name="research.collect_sources",
                        tool_arguments={"urls": [
                            "https://source-one.example/first",
                            "https://source-two.example/second",
                            "https://offline.example/unavailable",
                        ]},
                    ),
                    PlanStep(
                        step_id=dossier_id, title="Build dossier", objective="Persist collected evidence as a dossier",
                        tool_name="research.build_evidence_dossier", tool_arguments={"step_ids": [str(collect_id)]},
                        depends_on=(collect_id,),
                    ),
                    PlanStep(
                        step_id=synthesis_id, title="Synthesize evidence", objective="Write a deterministic cited summary",
                        tool_name="research.synthesize_dossier", tool_arguments={"dossier_step_id": str(dossier_id)},
                        depends_on=(dossier_id,),
                    ),
                    PlanStep(
                        step_id=publish_id, title="Publish report artifact", objective="Save cited Markdown after approval",
                        tool_name="research.publish_report",
                        tool_arguments={
                            "dossier_step_id": str(dossier_id), "synthesis_step_id": str(synthesis_id),
                            "filename": "local-research-report.md",
                        },
                        depends_on=(dossier_id, synthesis_id),
                    ),
                ),
            )
            store.save_plan(plan, owner_id, workspace_id, datetime.now(timezone.utc))

            worker = TaskWorker(store, create_plan_task_executor(store, gateway, str(tmp_path / "workspaces")))
            assert asyncio.run(worker.run_once()) is True
            paused = store.get(task_id, owner_id, workspace_id)
            events = store.events(task_id, owner_id, workspace_id)["events"]
            assert paused.status.value == "waiting_approval", [(event["event_type"], event["payload"]) for event in events]
            checkpoint = store.latest_checkpoint(task_id, owner_id, workspace_id)
            saved_results = checkpoint.state["step_results"]
            dossier = saved_results[str(dossier_id)]
            assert dossier["source_count"] == 2
            assert len(dossier["sources"]) == 2
            assert dossier["unavailable_sources"] == [
                {"url": "https://offline.example/unavailable", "status": "unavailable"}
            ]
            synthesis = saved_results[str(synthesis_id)]
            dossier_citations = {source["citation"] for source in dossier["sources"]}
            assert synthesis["citations"]
            assert set(synthesis["citations"]).issubset(dossier_citations)
            # Reopen the SQLite store while the task is paused to prove the
            # evidence dossier, synthesis and approval checkpoint are durable.
            store = SQLiteTaskStore(store_path)
            app.state.task_store = store
            reopened_checkpoint = store.latest_checkpoint(task_id, owner_id, workspace_id)
            assert reopened_checkpoint.state["step_results"][str(dossier_id)] == dossier

            assert client.get(f"/tasks/{task_id}", headers=other_headers).status_code == 404
            approval_list = client.get("/approvals", headers=owner_headers)
            assert approval_list.status_code == 200
            approvals = approval_list.json()
            assert len(approvals) == 1 and approvals[0]["tool_name"] == "research.publish_report"
            assert client.get("/approvals", headers=other_headers).json() == []
            assert client.get("/artifacts", headers=other_headers).json() == []

            # Citation identifiers are constrained to dossier entries; a
            # deterministic malformed model response is rejected explicitly.
            bad_gateway = ToolGateway()
            register_research_tool(
                bad_gateway, fetcher,
                synthesis_router=ModelRouter([DeterministicResearchModel("[ffffffffffffffff]")]),
            )
            with pytest.raises(ResearchFetchError, match="only the supplied source"):
                asyncio.run(bad_gateway.invoke(
                    "research.synthesize_dossier", {"dossier_step_id": "dossier"},
                    context={
                        "completed_step_ids": ["dossier"], "allowed_dependency_step_ids": ["dossier"],
                        "step_results": {"dossier": dossier},
                    },
                ))

            decision = client.post(
                f"/approvals/{approvals[0]['approval_id']}/decision",
                headers=owner_headers, json={"approved": True},
            )
            assert decision.status_code == 200
            worker = TaskWorker(store, create_plan_task_executor(store, gateway, str(tmp_path / "workspaces")))
            assert asyncio.run(worker.run_once()) is True
            assert store.get(task_id, owner_id, workspace_id).status.value == "succeeded"

            listed = client.get("/artifacts", headers=owner_headers)
            assert listed.status_code == 200 and len(listed.json()) == 1
            artifact = listed.json()[0]
            download = client.get(artifact["download_url"], headers=owner_headers)
            assert download.status_code == 200
            assert hashlib.sha256(download.content).hexdigest() == artifact["sha256"]
            assert citation in download.text
            assert client.get(artifact["download_url"], headers=other_headers).status_code == 404
            reopened_final = SQLiteTaskStore(store_path)
            assert reopened_final.get(task_id, owner_id, workspace_id).status.value == "succeeded"
    finally:
        asyncio.run(client_transport.aclose())
        for name in ("task_store", "tool_gateway", "artifact_store", "workspace_files", "worker", "worker_task", "worker_stop"):
            if hasattr(app.state, name):
                delattr(app.state, name)

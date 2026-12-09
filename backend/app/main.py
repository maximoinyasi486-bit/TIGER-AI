"""TIGER AI foundation API: health, project blueprint and persistent task workspace."""
import json
import os
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Query

from .tasking import TaskCreate, TaskRecord, TaskStatus, transition_task
from .task_store import SQLiteTaskStore, TaskNotFoundError

app = FastAPI(
    title="TIGER AI API",
    description="Foundation API for the Manus + Codex autonomous agent platform.",
    version="0.2.0",
)


@app.on_event("startup")
async def initialize_task_store() -> None:
    if getattr(app.state, "task_store", None) is None:
        database_path = os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3")
        app.state.task_store = SQLiteTaskStore(database_path)


def get_store(request: Request) -> SQLiteTaskStore:
    store = getattr(request.app.state, "task_store", None)
    if store is None:
        database_path = os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3")
        store = SQLiteTaskStore(database_path)
        request.app.state.task_store = store
    return store


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "tiger-ai-api", "version": "0.2.0"}


@app.get("/project/blueprint", tags=["project"])
async def project_blueprint() -> dict:
    blueprint_path = Path(__file__).with_name("project_blueprint.json")
    with blueprint_path.open("r", encoding="utf-8") as blueprint_file:
        return json.load(blueprint_file)


@app.post("/tasks", response_model=TaskRecord, status_code=201, tags=["tasks"])
async def create_task(payload: TaskCreate, request: Request) -> TaskRecord:
    task = TaskRecord(goal=payload.goal, budget=payload.budget)
    return get_store(request).create(task)


@app.get("/tasks", response_model=list[TaskRecord], tags=["tasks"])
async def list_tasks(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[TaskRecord]:
    return get_store(request).list(limit=limit)


@app.get("/tasks/{task_id}", response_model=TaskRecord, tags=["tasks"])
async def get_task(task_id: UUID, request: Request) -> TaskRecord:
    try:
        return get_store(request).get(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc


@app.get("/tasks/{task_id}/events", tags=["tasks"])
async def get_task_events(task_id: UUID, request: Request) -> list[dict]:
    try:
        return get_store(request).events(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc


@app.post("/tasks/{task_id}/cancel", response_model=TaskRecord, tags=["tasks"])
async def cancel_task(task_id: UUID, request: Request) -> TaskRecord:
    store = get_store(request)
    try:
        task = store.get(task_id)
        cancelled = transition_task(task, TaskStatus.CANCELLED)
        return store.update(cancelled, "task.cancelled")
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

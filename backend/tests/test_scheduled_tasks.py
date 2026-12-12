from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.scheduled_tasks import ScheduleInput, ScheduleStore
from backend.app.task_store import SQLiteTaskStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    app.state.task_store = SQLiteTaskStore(tmp_path / "schedule.sqlite3")
    app.state.schedule_store = ScheduleStore(tmp_path / "schedule.sqlite3")
    with TestClient(app) as test_client:
        yield test_client
    del app.state.task_store
    del app.state.schedule_store


def register(client, email):
    response = client.post("/auth/register", json={"email": email, "password": "correct-horse-battery-staple"})
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def payload(run_at=None, recurrence="once", **extra):
    return {"goal": "prepare a report", "recurrence": recurrence, "timezone": "Africa/Dar_es_Salaam", "run_at": run_at or (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), **extra}


def test_authenticated_schedule_crud_pause_resume_history_and_tenant_isolation(client):
    owner = register(client, "schedule-owner@example.com")
    other = register(client, "schedule-other@example.com")
    assert client.get("/scheduled-tasks").status_code == 401
    created = client.post("/scheduled-tasks", headers=owner, json=payload())
    assert created.status_code == 201
    schedule_id = created.json()["schedule_id"]
    assert client.get("/scheduled-tasks", headers=owner).json()[0]["timezone"] == "Africa/Dar_es_Salaam"
    assert client.get("/scheduled-tasks", headers=other).json() == []
    assert client.post(f"/scheduled-tasks/{schedule_id}/pause", headers=owner).json()["status"] == "paused"
    assert client.post(f"/scheduled-tasks/{schedule_id}/resume", headers=owner).json()["status"] == "active"
    assert client.get(f"/scheduled-tasks/{schedule_id}/history", headers=other).status_code == 404
    changed = client.put(f"/scheduled-tasks/{schedule_id}", headers=owner, json=payload(recurrence="weekly"))
    assert changed.status_code == 200 and changed.json()["recurrence"] == "weekly"
    assert client.delete(f"/scheduled-tasks/{schedule_id}", headers=owner).status_code == 204
    assert client.get(f"/scheduled-tasks/{schedule_id}/history", headers=owner).status_code == 404


def test_recurrence_validation_and_timezone_awareness():
    with pytest.raises(ValueError): ScheduleInput(**payload(recurrence="daily", run_at="2026-12-13T12:00:00"))
    with pytest.raises(ValueError): ScheduleInput(**payload(recurrence="custom"))
    with pytest.raises(ValueError): ScheduleInput(**payload(recurrence="daily", interval_minutes=15))
    custom = ScheduleInput(**payload(recurrence="custom", interval_minutes=30))
    assert custom.interval_minutes == 30


def test_restart_recovery_and_claim_is_single_occurrence(tmp_path):
    path = tmp_path / "persistent.sqlite3"
    owner, workspace = UUID(int=1), UUID(int=2)
    now = datetime.now(timezone.utc)
    store = ScheduleStore(path)
    item = store.create(owner, workspace, ScheduleInput(**payload(run_at=(now-timedelta(minutes=4)).isoformat(), recurrence="hourly")), now)
    reopened = ScheduleStore(path)
    def claim(_): return reopened.claim_due(now)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(claim, range(4)))
    claims = [result for result in results if result is not None]
    assert len(claims) == 1
    assert len(reopened.history(item["schedule_id"], owner, workspace)) == 1
    assert reopened.get(item["schedule_id"], owner, workspace)["next_run_at"] > now.isoformat()


def test_schedule_custom_interval_and_once_completion(tmp_path):
    store = ScheduleStore(tmp_path / "run.sqlite3")
    owner, workspace = UUID(int=3), UUID(int=4)
    now = datetime.now(timezone.utc)
    custom = store.create(owner, workspace, ScheduleInput(**payload(run_at=(now-timedelta(minutes=40)).isoformat(), recurrence="custom", interval_minutes=15)), now)
    claimed = store.claim_due(now)
    assert claimed["schedule_id"] == custom["schedule_id"]
    assert datetime.fromisoformat(store.get(custom["schedule_id"], owner, workspace)["next_run_at"]) > now
    once = store.create(owner, workspace, ScheduleInput(**payload(run_at=(now-timedelta(seconds=1)).isoformat())), now)
    claimed_once = store.claim_due(now)
    assert claimed_once["schedule_id"] == once["schedule_id"]
    assert store.get(once["schedule_id"], owner, workspace)["status"] == "completed"


def test_daily_recurrence_keeps_local_wall_time_across_dst(tmp_path):
    from backend.app.scheduled_tasks import next_occurrence
    schedule = {
        "timezone": "Europe/Berlin", "recurrence": "daily", "interval_minutes": None,
        "next_run_at": "2026-03-28T08:00:00+00:00",  # 09:00 before DST starts
    }
    following = next_occurrence(schedule, datetime(2026, 3, 28, 8, 1, tzinfo=timezone.utc))
    local = following.astimezone(__import__("zoneinfo").ZoneInfo("Europe/Berlin"))
    assert (local.day, local.hour, local.minute) == (29, 9, 0)


def test_stale_claim_recovers_same_task_bounded_and_fenced(tmp_path):
    store=ScheduleStore(tmp_path / "recovery.sqlite3")
    owner,workspace=UUID(int=10),UUID(int=11);now=datetime.now(timezone.utc)
    item=store.create(owner,workspace,ScheduleInput(**payload(run_at=(now-timedelta(seconds=1)).isoformat())),now)
    execution=store.claim_due(now)
    recovered=store.claim_stale_execution(now+timedelta(minutes=11),now+timedelta(minutes=1))
    assert recovered["execution_id"]==execution["execution_id"]
    assert recovered["goal"]=="prepare a report" and recovered["attempts"]==1
    assert store.claim_stale_execution(now+timedelta(minutes=12),now+timedelta(minutes=2)) is None
    store.finish_execution(execution["execution_id"],"succeeded",UUID(execution["execution_id"]),"done",now+timedelta(minutes=12))
    assert store.history(item["schedule_id"],owner,workspace)[0]["status"]=="succeeded"


def test_stale_execution_fails_closed_after_attempt_budget(tmp_path):
    store=ScheduleStore(tmp_path / "retry-cap.sqlite3")
    owner,workspace=UUID(int=12),UUID(int=13);now=datetime.now(timezone.utc)
    item=store.create(owner,workspace,ScheduleInput(**payload(run_at=(now-timedelta(seconds=1)).isoformat())),now)
    execution=store.claim_due(now)
    for _ in range(3):store.record_attempt(execution["execution_id"],now)
    assert store.claim_stale_execution(now+timedelta(minutes=11),now+timedelta(minutes=1)) is None
    history=store.history(item["schedule_id"],owner,workspace)[0]
    assert history["status"]=="failed" and "limit reached" in history["log"]


@pytest.mark.asyncio
async def test_background_scheduler_hands_plan_to_existing_task_store(tmp_path, monkeypatch):
    import asyncio
    import backend.app.main as main
    from backend.app.planning import PlanStep, TaskPlan
    store=SQLiteTaskStore(tmp_path / "worker.sqlite3");scheduler=ScheduleStore(tmp_path / "worker.sqlite3")
    owner,workspace=store.create_user("worker@example.com","hash",datetime.now(timezone.utc).isoformat())
    monkeypatch.setattr(app.state,"task_store",store,raising=False)
    monkeypatch.setattr(app.state,"schedule_store",scheduler,raising=False)
    class Engine:
        async def plan(self,task):
            return TaskPlan(task_id=task.task_id,summary="scheduled plan",steps=(PlanStep(title="Review",objective="Prepare the requested report"),))
    monkeypatch.setattr(main,"get_planning_engine",lambda request,user:Engine())
    now=datetime.now(timezone.utc)
    item=scheduler.create(owner,workspace,ScheduleInput(**payload(run_at=(now-timedelta(seconds=2)).isoformat())),now)
    stop=asyncio.Event();worker=asyncio.create_task(main.schedule_worker(stop))
    try:
        for _ in range(30):
            history=scheduler.history(item["schedule_id"],owner,workspace)
            if history and history[0]["status"]=="queued":break
            await asyncio.sleep(.05)
        assert history[0]["status"]=="queued", history[0]["log"]
        task_id=UUID(history[0]["task_id"])
        assert store.get(task_id,owner,workspace).goal=="prepare a report"
        assert store.get_plan(task_id,owner,workspace).summary=="scheduled plan"
        assert "handed" in history[0]["log"]
    finally:
        stop.set();await worker

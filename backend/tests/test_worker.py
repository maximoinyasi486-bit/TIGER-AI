from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from backend.app.task_store import SQLiteTaskStore
from backend.app.tasking import TaskRecord, TaskStatus, transition_task
from backend.app.worker import TaskCancelled, TaskWorker
from backend.app.execution import RetryableExecutionError


def make_task(store, goal="Run worker", budget=None):
    now = datetime.now(timezone.utc).isoformat()
    user_id, workspace_id = store.create_user(
        f"{UUID(int=1)}@example.com", "not-a-real-password-hash", now
    )
    task = TaskRecord(goal=goal, **({"budget": budget} if budget else {}))
    return store.create(task, user_id, workspace_id)


class CheckpointingExecutor:
    async def execute(self, task, checkpoint_state, context):
        context.tracker.consume_step()
        context.checkpoint({"progress": "first-step"})
        return {"ok": True}


class FailingExecutor:
    async def execute(self, task, checkpoint_state, context):
        context.tracker.consume_step()
        context.checkpoint({"progress": "saved-before-failure"})
        raise RuntimeError("simulated worker failure")


class ResumeExecutor:
    async def execute(self, task, checkpoint_state, context):
        assert checkpoint_state["progress"] == "saved-before-failure"
        assert checkpoint_state["_tiger_ai_budget"]["steps"] == 1
        context.tracker.consume_step()
        return {"resumed": True}


class CancellingExecutor:
    def __init__(self, store):
        self.store = store

    async def execute(self, task, checkpoint_state, context):
        cancelled = transition_task(task, TaskStatus.CANCELLED)
        self.store.update(cancelled, "task.cancelled", task.owner_id, task.workspace_id)
        context.check_cancelled()


@pytest.mark.asyncio
async def test_worker_claims_and_completes_one_durable_task(tmp_path):
    store = SQLiteTaskStore(tmp_path / "worker.sqlite3")
    task = make_task(store)
    worker = TaskWorker(store, CheckpointingExecutor())

    assert await worker.run_once() is True
    completed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert completed.status == TaskStatus.SUCCEEDED
    events = store.events(task.task_id, task.owner_id, task.workspace_id)["events"]
    assert [event["event_type"] for event in events] == [
        "task.created", "task.claimed", "task.started",
        "task.checkpoint.created", "task.succeeded",
    ]
    assert await worker.run_once() is False


@pytest.mark.asyncio
async def test_worker_failure_can_resume_from_exact_saved_checkpoint(tmp_path):
    store = SQLiteTaskStore(tmp_path / "resume.sqlite3")
    task = make_task(store)
    assert await TaskWorker(store, FailingExecutor()).run_once() is True
    failed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert failed.status == TaskStatus.FAILED
    checkpoint = store.latest_checkpoint(task.task_id, task.owner_id, task.workspace_id)

    resumed = transition_task(failed, TaskStatus.QUEUED).model_copy(
        update={"resume_checkpoint_id": checkpoint.checkpoint_id}
    )
    store.update(resumed, "task.resumed", task.owner_id, task.workspace_id)
    assert await TaskWorker(store, ResumeExecutor()).run_once() is True
    completed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert completed.status == TaskStatus.SUCCEEDED
    assert completed.resume_checkpoint_id is None


@pytest.mark.asyncio
async def test_worker_observes_owner_cancellation_without_overwriting_it(tmp_path):
    store = SQLiteTaskStore(tmp_path / "cancel.sqlite3")
    task = make_task(store)
    assert await TaskWorker(store, CancellingExecutor(store)).run_once() is True
    current = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert current.status == TaskStatus.CANCELLED


@pytest.mark.asyncio
async def test_worker_marks_budget_exhaustion_failed(tmp_path):
    store = SQLiteTaskStore(tmp_path / "budget.sqlite3")
    from backend.app.tasking import ExecutionBudget
    task = make_task(store, budget=ExecutionBudget(max_steps=1))
    
    class OverBudgetExecutor:
        async def execute(self, task, checkpoint_state, context):
            context.tracker.consume_step()
            context.tracker.consume_step()

    assert await TaskWorker(store, OverBudgetExecutor()).run_once() is True
    assert store.get(task.task_id, task.owner_id, task.workspace_id).status == TaskStatus.FAILED


def test_atomic_claim_does_not_claim_same_task_twice(tmp_path):
    store = SQLiteTaskStore(tmp_path / "claim.sqlite3")
    task = make_task(store)
    first = store.claim_next_task(uuid4())
    second = store.claim_next_task(uuid4())
    assert first.task_id == task.task_id
    assert second is None


@pytest.mark.asyncio
async def test_worker_serve_polls_and_stops_gracefully(tmp_path):
    store = SQLiteTaskStore(tmp_path / "serve.sqlite3")
    task = make_task(store)
    stop = __import__("asyncio").Event()

    class StopAfterExecution:
        async def execute(self, task, checkpoint_state, context):
            stop.set()
            return {"ok": True}

    worker = TaskWorker(store, StopAfterExecution())
    await worker.serve(stop, idle_sleep_seconds=0.05)
    assert store.get(task.task_id, task.owner_id, task.workspace_id).status == TaskStatus.SUCCEEDED


@pytest.mark.asyncio
async def test_worker_rejects_unbounded_poll_interval(tmp_path):
    store = SQLiteTaskStore(tmp_path / "serve-bound.sqlite3")
    worker = TaskWorker(store, CheckpointingExecutor())
    with pytest.raises(ValueError, match="between 0.05 and 30"):
        await worker.serve(__import__("asyncio").Event(), idle_sleep_seconds=100)



def test_expired_worker_lease_requeues_from_latest_checkpoint_and_fences_old_worker(tmp_path):
    from backend.app.task_store import TaskNotFoundError

    store = SQLiteTaskStore(tmp_path / "lease-recovery.sqlite3")
    task = make_task(store)
    old_worker = uuid4()
    claimed = store.claim_next_task(old_worker, lease_seconds=1)
    checkpoint = store.create_checkpoint(
        task.task_id, task.owner_id, task.workspace_id,
        {"step": "durable"}, datetime.now(timezone.utc),
    )
    expired_at = datetime.now(timezone.utc) + timedelta(seconds=2)

    recovered = store.recover_expired_tasks(expired_at)
    assert len(recovered) == 1
    assert recovered[0].status == TaskStatus.QUEUED
    assert recovered[0].resume_checkpoint_id == checkpoint.checkpoint_id
    assert store.heartbeat_task(task.task_id, old_worker) is False

    new_worker = uuid4()
    reclaimed = store.claim_next_task(new_worker)
    assert reclaimed.task_id == task.task_id
    with pytest.raises(TaskNotFoundError, match="lease lost"):
        store.update_leased(
            transition_task(reclaimed, TaskStatus.RUNNING),
            "task.started", task.owner_id, task.workspace_id, old_worker,
        )


def test_expired_worker_without_checkpoint_fails_closed(tmp_path):
    store = SQLiteTaskStore(tmp_path / "lease-no-checkpoint.sqlite3")
    task = make_task(store)
    worker_id = uuid4()
    store.claim_next_task(worker_id, lease_seconds=1)
    expired_at = datetime.now(timezone.utc) + timedelta(seconds=2)

    recovered = store.recover_expired_tasks(expired_at)
    assert len(recovered) == 1
    assert recovered[0].status == TaskStatus.FAILED
    assert recovered[0].resume_checkpoint_id is None
    assert store.recover_expired_tasks(expired_at) == []


def test_worker_heartbeat_extends_only_current_live_lease(tmp_path):
    store = SQLiteTaskStore(tmp_path / "lease-heartbeat.sqlite3")
    task = make_task(store)
    worker_id = uuid4()
    store.claim_next_task(worker_id, lease_seconds=1)

    assert store.heartbeat_task(task.task_id, worker_id, lease_seconds=30) is True
    assert store.heartbeat_task(task.task_id, uuid4(), lease_seconds=30) is False



def test_expired_worker_cannot_write_checkpoint_after_lease_loss(tmp_path):
    from backend.app.task_store import TaskNotFoundError

    store = SQLiteTaskStore(tmp_path / "lease-checkpoint-fence.sqlite3")
    task = make_task(store)
    worker_id = uuid4()
    store.claim_next_task(worker_id, lease_seconds=1)
    expired_at = datetime.now(timezone.utc) + timedelta(seconds=2)
    store.recover_expired_tasks(expired_at)

    with pytest.raises(TaskNotFoundError, match="checkpoint write fenced"):
        store.create_checkpoint(
            task.task_id, task.owner_id, task.workspace_id,
            {"unsafe": "stale"}, datetime.now(timezone.utc), worker_id,
        )



def test_owner_cancellation_releases_active_worker_lease(tmp_path):
    store = SQLiteTaskStore(tmp_path / "cancel-release-lease.sqlite3")
    task = make_task(store)
    worker_id = uuid4()
    store.claim_next_task(worker_id)
    cancelled = transition_task(
        store.get(task.task_id, task.owner_id, task.workspace_id),
        TaskStatus.CANCELLED,
    )
    store.update(cancelled, "task.cancelled", task.owner_id, task.workspace_id)

    with store._connect() as connection:
        row = connection.execute(
            "SELECT lease_owner,lease_expires_at FROM tasks WHERE task_id=?",
            (str(task.task_id),),
        ).fetchone()
    assert row["lease_owner"] is None
    assert row["lease_expires_at"] is None



@pytest.mark.asyncio
async def test_worker_retries_only_explicit_safe_transient_failures(tmp_path):
    store = SQLiteTaskStore(tmp_path / "retry-once.sqlite3")
    task = make_task(store)
    calls = []

    class RetryOnceExecutor:
        async def execute(self, task, checkpoint_state, context):
            calls.append(1)
            context.tracker.consume_step()
            if len(calls) == 1:
                raise RetryableExecutionError("Temporary failure before dispatch")
            return {"ok": True}

    worker = TaskWorker(store, RetryOnceExecutor())
    assert await worker.run_once() is True
    queued = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert queued.status == TaskStatus.QUEUED
    assert queued.resume_checkpoint_id is not None
    checkpoint = store.get_checkpoint(
        queued.resume_checkpoint_id, task.task_id, task.owner_id, task.workspace_id
    )
    assert checkpoint.state["_tiger_ai_budget"]["retries"] == 1

    assert await worker.run_once() is True
    completed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert completed.status == TaskStatus.SUCCEEDED
    assert calls == [1, 1]


@pytest.mark.asyncio
async def test_worker_stops_after_retry_budget_is_exhausted(tmp_path):
    from backend.app.tasking import ExecutionBudget

    store = SQLiteTaskStore(tmp_path / "retry-budget.sqlite3")
    task = make_task(store, budget=ExecutionBudget(max_retries=1))

    class AlwaysRetryExecutor:
        async def execute(self, task, checkpoint_state, context):
            context.tracker.consume_step()
            raise RetryableExecutionError("Temporary failure before dispatch")

    worker = TaskWorker(store, AlwaysRetryExecutor())
    assert await worker.run_once() is True
    assert store.get(task.task_id, task.owner_id, task.workspace_id).status == TaskStatus.QUEUED
    assert await worker.run_once() is True
    failed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert failed.status == TaskStatus.FAILED


@pytest.mark.asyncio
async def test_worker_does_not_retry_unclassified_failures(tmp_path):
    store = SQLiteTaskStore(tmp_path / "no-blind-retry.sqlite3")
    task = make_task(store)

    class UnknownFailureExecutor:
        async def execute(self, task, checkpoint_state, context):
            raise TimeoutError("Ambiguous remote outcome")

    assert await TaskWorker(store, UnknownFailureExecutor()).run_once() is True
    failed = store.get(task.task_id, task.owner_id, task.workspace_id)
    assert failed.status == TaskStatus.FAILED
    assert failed.resume_checkpoint_id is None



@pytest.mark.asyncio
async def test_plan_executor_worker_skips_queued_tasks_without_a_saved_plan(tmp_path):
    store = SQLiteTaskStore(tmp_path / "plan-required.sqlite3")
    task = make_task(store)

    class PlanRequiredExecutor:
        requires_persisted_plan = True

        async def execute(self, task, checkpoint_state, context):
            return {"unexpected": True}

    worker = TaskWorker(store, PlanRequiredExecutor())
    assert await worker.run_once() is False
    assert store.get(task.task_id, task.owner_id, task.workspace_id).status == TaskStatus.QUEUED

    from backend.app.planning import PlanStep, TaskPlan
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Ready to execute",
        steps=(PlanStep(title="Prepared", objective="Prepared step"),),
    )
    store.save_plan(plan, task.owner_id, task.workspace_id, datetime.now(timezone.utc))
    assert await worker.run_once() is True
    assert store.get(task.task_id, task.owner_id, task.workspace_id).status == TaskStatus.SUCCEEDED

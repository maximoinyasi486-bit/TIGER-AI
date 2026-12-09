"""Cooperative SQLite-backed task worker.

Workers poll durable queued task rows; execution is injected so model/tool
providers remain explicit dependencies. The worker never fabricates inference.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID, uuid4

from .execution import BudgetExceededError, ExecutionBudgetTracker, RetryableExecutionError
from .tool_gateway import ApprovalRequired
from .task_store import CheckpointNotFoundError, SQLiteTaskStore, TaskNotFoundError
from .tasking import TaskRecord, TaskStatus, transition_task


class TaskCancelled(RuntimeError):
    """Raised when a running task is cancelled by its owner."""


class TaskExecutor(Protocol):
    async def execute(
        self,
        task: TaskRecord,
        checkpoint_state: dict[str, Any] | None,
        context: "TaskExecutionContext",
    ) -> dict[str, Any]: ...


class TaskExecutionContext:
    def __init__(self, store: SQLiteTaskStore, task: TaskRecord, tracker: ExecutionBudgetTracker, worker_id: UUID):
        self.store = store
        self.task = task
        self.tracker = tracker
        self.worker_id = worker_id

    def check_cancelled(self) -> None:
        current = self.store.get(self.task.task_id, self.task.owner_id, self.task.workspace_id)
        if current.status == TaskStatus.CANCELLED:
            raise TaskCancelled("Task was cancelled")
        if not self.store.heartbeat_task(self.task.task_id, self.worker_id):
            raise TaskCancelled("Worker lease lost; stale execution is fenced")
        self.tracker.check_runtime()

    def checkpoint(self, state: dict[str, Any]) -> UUID:
        self.check_cancelled()
        merged = dict(state)
        merged["_tiger_ai_budget"] = self.tracker.snapshot()
        encoded_size = len(__import__("json").dumps(merged, ensure_ascii=False).encode("utf-8"))
        if encoded_size > 65536:
            raise ValueError("Checkpoint state exceeds 64 KiB")
        created = datetime.now(timezone.utc)
        checkpoint = self.store.create_checkpoint(
            self.task.task_id, self.task.owner_id, self.task.workspace_id, merged, created, self.worker_id
        )
        return checkpoint.checkpoint_id


class TaskWorker:
    """Runs one durable queued task per poll; use multiple workers safely."""

    def __init__(self, store: SQLiteTaskStore, executor: TaskExecutor):
        self.store = store
        self.executor = executor
        self.worker_id = uuid4()

    async def serve(self, stop_event: asyncio.Event, *, idle_sleep_seconds: float = 0.5) -> None:
        """Poll durable storage until asked to stop; safe for a supervised process."""
        if not 0.05 <= idle_sleep_seconds <= 30:
            raise ValueError("idle_sleep_seconds must be between 0.05 and 30")
        while not stop_event.is_set():
            self.store.recover_expired_tasks()
            worked = await self.run_once()
            if not worked:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=idle_sleep_seconds)
                except asyncio.TimeoutError:
                    pass

    async def run_once(self) -> bool:
        task = self.store.claim_next_task(
            self.worker_id,
            require_plan=getattr(self.executor, "requires_persisted_plan", False),
        )
        if task is None:
            return False
        owner_id, workspace_id = task.owner_id, task.workspace_id
        tracker = None
        context = None
        try:
            checkpoint_state = None
            if task.resume_checkpoint_id:
                checkpoint = self.store.get_checkpoint(
                    task.resume_checkpoint_id, task.task_id, owner_id, workspace_id
                )
                checkpoint_state = checkpoint.state
            budget_state = (checkpoint_state or {}).get("_tiger_ai_budget", {})
            tracker = ExecutionBudgetTracker(task.budget, budget_state)
            running = transition_task(task, TaskStatus.RUNNING)
            task = self.store.update_leased(running, "task.started", owner_id, workspace_id, self.worker_id)
            context = TaskExecutionContext(self.store, task, tracker, self.worker_id)
            result = await self.executor.execute(task, checkpoint_state, context)
            context.check_cancelled()
            latest = self.store.get(task.task_id, owner_id, workspace_id)
            if latest.status == TaskStatus.CANCELLED:
                return True
            completed = transition_task(latest, TaskStatus.SUCCEEDED)
            completed = completed.model_copy(update={"resume_checkpoint_id": None})
            self.store.update_leased(completed, "task.succeeded", owner_id, workspace_id, self.worker_id)
            return True
        except RetryableExecutionError:
            try:
                if tracker is None or context is None:
                    raise ValueError("Retryable failure occurred before worker context initialization")
                tracker.consume_retry()
                latest = self.store.get(task.task_id, owner_id, workspace_id)
                if latest.status != TaskStatus.RUNNING:
                    return True
                try:
                    checkpoint_state = self.store.latest_checkpoint(
                        task.task_id, owner_id, workspace_id
                    ).state
                except CheckpointNotFoundError:
                    checkpoint_state = {}
                context.checkpoint(checkpoint_state)
                checkpoint = self.store.latest_checkpoint(task.task_id, owner_id, workspace_id)
                failed = transition_task(latest, TaskStatus.FAILED)
                queued = transition_task(failed, TaskStatus.QUEUED).model_copy(
                    update={"resume_checkpoint_id": checkpoint.checkpoint_id}
                )
                self.store.update_leased(
                    queued, "task.retry_scheduled", owner_id, workspace_id, self.worker_id
                )
            except BudgetExceededError:
                try:
                    latest = self.store.get(task.task_id, owner_id, workspace_id)
                    if latest.status == TaskStatus.RUNNING:
                        failed = transition_task(latest, TaskStatus.FAILED)
                        self.store.update_leased(
                            failed, "task.retry_budget_exhausted", owner_id, workspace_id, self.worker_id
                        )
                except (TaskNotFoundError, ValueError):
                    pass
            except (TaskNotFoundError, ValueError):
                # Lost leases and invalid retry checkpoints fail closed; never replay blindly.
                try:
                    latest = self.store.get(task.task_id, owner_id, workspace_id)
                    if latest.status == TaskStatus.RUNNING:
                        failed = transition_task(latest, TaskStatus.FAILED)
                        self.store.update_leased(
                            failed, "task.retry_failed", owner_id, workspace_id, self.worker_id
                        )
                except (TaskNotFoundError, ValueError):
                    pass
            return True
        except ApprovalRequired as approval:
            try:
                latest = self.store.get(task.task_id, owner_id, workspace_id)
                if latest.status == TaskStatus.RUNNING:
                    waiting = transition_task(latest, TaskStatus.WAITING_APPROVAL)
                    self.store.create_approval_request(
                        waiting, approval, self.worker_id, datetime.now(timezone.utc)
                    )
            except (TaskNotFoundError, ValueError):
                pass
            return True
        except TaskCancelled:
            return True
        except (BudgetExceededError, CheckpointNotFoundError, TaskNotFoundError, Exception) as error:
            try:
                latest = self.store.get(task.task_id, owner_id, workspace_id)
                if latest.status not in {TaskStatus.CANCELLED, TaskStatus.SUCCEEDED, TaskStatus.FAILED}:
                    failed = transition_task(latest, TaskStatus.FAILED)
                    self.store.update_leased(
                        failed.model_copy(update={"resume_checkpoint_id": latest.resume_checkpoint_id}),
                        "task.failed",
                        owner_id,
                        workspace_id,
                        self.worker_id,
                    )
            except (TaskNotFoundError, ValueError):
                pass
            return True

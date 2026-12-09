"""Runtime-enforced execution budgets with checkpoint-safe counters.

This module provides the guard used by future workers. It does not execute tools
or call a model; callers must invoke the consume methods before each operation.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .tasking import ExecutionBudget


class BudgetExceededError(RuntimeError):
    """Raised before an operation would exceed its task execution budget."""


class RetryableExecutionError(RuntimeError):
    """Transient failure guaranteed to occur before any external side effect.

    Tool adapters must never raise this after an action may have started.
    Ambiguous network timeouts and partially completed actions are not retryable.
    """


class ExecutionBudgetTracker:
    """Track step, tool, retry and wall-clock usage for one task attempt chain."""

    def __init__(
        self,
        budget: ExecutionBudget,
        state: dict[str, Any] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        state = state or {}
        self.budget = budget
        self._clock = clock
        self._started_at = clock()
        self._elapsed_before_resume = float(state.get("elapsed_seconds", 0.0))
        self.steps = self._counter(state, "steps")
        self.tool_calls = self._counter(state, "tool_calls")
        self.retries = self._counter(state, "retries")
        self.check_runtime()

    @staticmethod
    def _counter(state: dict[str, Any], name: str) -> int:
        value = state.get(name, 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"Checkpoint budget counter '{name}' must be a non-negative integer")
        return value

    @property
    def elapsed_seconds(self) -> float:
        return self._elapsed_before_resume + max(0.0, self._clock() - self._started_at)

    def check_runtime(self) -> None:
        if self.elapsed_seconds >= self.budget.max_runtime_seconds:
            raise BudgetExceededError("Task runtime budget exhausted")

    def consume_step(self) -> int:
        self.check_runtime()
        if self.steps >= self.budget.max_steps:
            raise BudgetExceededError("Task step budget exhausted")
        self.steps += 1
        return self.steps

    def consume_tool_call(self) -> int:
        self.check_runtime()
        if self.tool_calls >= self.budget.max_tool_calls:
            raise BudgetExceededError("Task tool-call budget exhausted")
        self.tool_calls += 1
        return self.tool_calls

    def consume_retry(self) -> int:
        self.check_runtime()
        if self.retries >= self.budget.max_retries:
            raise BudgetExceededError("Task retry budget exhausted")
        self.retries += 1
        return self.retries

    def snapshot(self) -> dict[str, int | float]:
        """Return JSON-safe counters suitable for a task checkpoint."""
        return {
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "retries": self.retries,
            "elapsed_seconds": self.elapsed_seconds,
        }

import pytest

from backend.app.execution import BudgetExceededError, ExecutionBudgetTracker
from backend.app.tasking import ExecutionBudget


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_step_tool_and_retry_budgets_are_enforced_before_overrun():
    tracker = ExecutionBudgetTracker(
        ExecutionBudget(max_steps=1, max_tool_calls=1, max_retries=1)
    )
    assert tracker.consume_step() == 1
    assert tracker.consume_tool_call() == 1
    assert tracker.consume_retry() == 1
    with pytest.raises(BudgetExceededError, match="step"):
        tracker.consume_step()
    with pytest.raises(BudgetExceededError, match="tool-call"):
        tracker.consume_tool_call()
    with pytest.raises(BudgetExceededError, match="retry"):
        tracker.consume_retry()


def test_zero_tool_and_retry_budgets_block_first_operation():
    tracker = ExecutionBudgetTracker(ExecutionBudget(max_tool_calls=0, max_retries=0))
    with pytest.raises(BudgetExceededError, match="tool-call"):
        tracker.consume_tool_call()
    with pytest.raises(BudgetExceededError, match="retry"):
        tracker.consume_retry()


def test_runtime_budget_is_enforced_before_next_operation():
    clock = FakeClock()
    tracker = ExecutionBudgetTracker(
        ExecutionBudget(max_runtime_seconds=2), clock=clock
    )
    tracker.consume_step()
    clock.advance(2)
    with pytest.raises(BudgetExceededError, match="runtime"):
        tracker.consume_step()


def test_budget_counters_and_elapsed_time_survive_checkpoint_resume():
    clock = FakeClock()
    budget = ExecutionBudget(max_steps=4, max_tool_calls=3, max_retries=2, max_runtime_seconds=10)
    first = ExecutionBudgetTracker(budget, clock=clock)
    first.consume_step()
    first.consume_tool_call()
    first.consume_retry()
    clock.advance(3)
    checkpoint = first.snapshot()

    resumed = ExecutionBudgetTracker(budget, checkpoint, clock=clock)
    assert resumed.snapshot()["steps"] == 1
    assert resumed.snapshot()["tool_calls"] == 1
    assert resumed.snapshot()["retries"] == 1
    assert resumed.snapshot()["elapsed_seconds"] == 3
    resumed.consume_step()
    clock.advance(7)
    with pytest.raises(BudgetExceededError, match="runtime"):
        resumed.consume_tool_call()


def test_invalid_checkpoint_counters_are_rejected():
    with pytest.raises(ValueError, match="non-negative integer"):
        ExecutionBudgetTracker(ExecutionBudget(), {"steps": -1})


def test_checkpoint_already_over_runtime_budget_is_rejected():
    with pytest.raises(BudgetExceededError, match="runtime"):
        ExecutionBudgetTracker(
            ExecutionBudget(max_runtime_seconds=5),
            {"elapsed_seconds": 5},
        )

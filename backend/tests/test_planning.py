import pytest

from backend.app.planning import (
    InvalidPlanError, PlanStep, PlanningEngine, Supervisor, TaskPlan,
)
from backend.app.tasking import TaskRecord, ExecutionBudget


class StubPlanner:
    def __init__(self, plan):
        self.plan = plan

    async def create_plan(self, task):
        return self.plan


@pytest.mark.asyncio
async def test_supervisor_prepares_plan_for_matching_task():
    task = TaskRecord(goal="Research a topic")
    plan = TaskPlan(task_id=task.task_id, summary="Research workflow", steps=(
        PlanStep(title="Find sources", objective="Identify reliable sources"),
    ))
    result = await Supervisor(PlanningEngine(StubPlanner(plan))).prepare(task)
    assert result.task_id == task.task_id
    assert len(result.steps) == 1


@pytest.mark.asyncio
async def test_planner_cannot_return_plan_for_another_task():
    task = TaskRecord(goal="Research a topic")
    other = TaskRecord(goal="Different task")
    plan = TaskPlan(task_id=other.task_id, summary="Wrong task", steps=(
        PlanStep(title="Step", objective="Do work"),
    ))
    with pytest.raises(InvalidPlanError, match="different task"):
        await PlanningEngine(StubPlanner(plan)).plan(task)


@pytest.mark.asyncio
async def test_planner_cannot_exceed_step_budget():
    task = TaskRecord(goal="Small task", budget=ExecutionBudget(max_steps=1))
    plan = TaskPlan(task_id=task.task_id, summary="Too many steps", steps=(
        PlanStep(title="One", objective="First"),
        PlanStep(title="Two", objective="Second"),
    ))
    with pytest.raises(InvalidPlanError, match="step budget"):
        await PlanningEngine(StubPlanner(plan)).plan(task)

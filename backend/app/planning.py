"""Validated plans and a provider-independent supervisor boundary.

The planning engine validates plans returned by a future planner/model adapter.
It deliberately does not invent model output or execute steps itself.
"""
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .tasking import ExecutionBudget, TaskRecord


class PlanStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_id: UUID = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=2_000)
    tool_name: str | None = Field(default=None, min_length=1, max_length=100)
    requires_approval: bool = False


class TaskPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: UUID
    summary: str = Field(min_length=1, max_length=2_000)
    steps: tuple[PlanStep, ...] = Field(min_length=1, max_length=200)


class Planner(Protocol):
    async def create_plan(self, task: TaskRecord) -> TaskPlan: ...


class InvalidPlanError(ValueError):
    """Raised when a planner returns a plan that violates task constraints."""


class PlanningEngine:
    def __init__(self, planner: Planner) -> None:
        self._planner = planner

    async def plan(self, task: TaskRecord) -> TaskPlan:
        plan = await self._planner.create_plan(task)
        if plan.task_id != task.task_id:
            raise InvalidPlanError("Planner returned a plan for a different task")
        if len(plan.steps) > task.budget.max_steps:
            raise InvalidPlanError("Plan exceeds the task step budget")
        return plan


class Supervisor:
    """Coordinates planning only; execution is delegated to a separate runtime."""

    def __init__(self, planning_engine: PlanningEngine) -> None:
        self._planning_engine = planning_engine

    async def prepare(self, task: TaskRecord) -> TaskPlan:
        return await self._planning_engine.plan(task)

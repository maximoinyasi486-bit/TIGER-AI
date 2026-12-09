"""Validated task plans and a model-backed planning boundary."""
import json
from typing import Any, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .providers import ModelRequest, ModelRouter
from .tasking import TaskRecord


class PlanStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_id: UUID = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=2_000)
    tool_name: str | None = Field(default=None, min_length=1, max_length=100)
    requires_approval: bool = False
    depends_on: tuple[UUID, ...] = ()
    tool_arguments: dict[str, Any] = Field(default_factory=dict)


class TaskPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: UUID
    summary: str = Field(min_length=1, max_length=2_000)
    steps: tuple[PlanStep, ...] = Field(min_length=1, max_length=200)


class Planner(Protocol):
    async def create_plan(self, task: TaskRecord) -> TaskPlan: ...


class InvalidPlanError(ValueError):
    """Raised when a planner returns a plan that violates task constraints."""


class ModelBackedPlanner:
    """Turn a task goal into a strict JSON plan using a configured model router."""

    def __init__(self, router: ModelRouter) -> None:
        self._router = router

    async def create_plan(self, task: TaskRecord) -> TaskPlan:
        system = (
            "You are TIGER AI's planning component. Return only one JSON object matching "
            "the requested schema. Do not execute tools, claim actions were performed, or "
            "include markdown fences. Use unique step_id UUIDs. depends_on must reference "
            "other step_id values in this plan. Mark requires_approval true for destructive, "
            "financial, publishing, deployment, secret, or otherwise high-impact actions. "
            "Prefer read-only and reversible steps."
        )
        schema = {
            "task_id": str(task.task_id),
            "summary": "short plan summary",
            "steps": [{
                "step_id": "UUID",
                "title": "short title",
                "objective": "specific measurable objective",
                "tool_name": None,
                "tool_arguments": {},
                "requires_approval": False,
                "depends_on": [],
            }],
        }
        prompt = json.dumps({
            "goal": task.goal,
            "task_id": str(task.task_id),
            "max_steps": task.budget.max_steps,
            "required_output_shape": schema,
        }, ensure_ascii=False)
        response = await self._router.generate(ModelRequest(
            system_instruction=system,
            prompt=prompt,
            max_output_tokens=min(4096, max(512, task.budget.max_steps * 160)),
        ))
        try:
            return TaskPlan.model_validate_json(response.text)
        except ValueError as error:
            raise InvalidPlanError("Model returned a plan that is not valid TIGER AI plan JSON") from error


def _contains_secret_argument(value: Any) -> bool:
    sensitive = ("password", "secret", "token", "authorization", "api_key", "private_key")
    if isinstance(value, dict):
        return any(
            any(part in str(key).lower() for part in sensitive)
            or _contains_secret_argument(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_secret_argument(item) for item in value)
    return False


class PlanningEngine:
    def __init__(self, planner: Planner) -> None:
        self._planner = planner

    async def plan(self, task: TaskRecord) -> TaskPlan:
        plan = await self._planner.create_plan(task)
        if plan.task_id != task.task_id:
            raise InvalidPlanError("Planner returned a plan for a different task")
        if len(plan.steps) > task.budget.max_steps:
            raise InvalidPlanError("Plan exceeds the task step budget")

        step_ids = [step.step_id for step in plan.steps]
        if len(step_ids) != len(set(step_ids)):
            raise InvalidPlanError("Plan contains duplicate step IDs")
        known = set(step_ids)
        if any(_contains_secret_argument(step.tool_arguments) for step in plan.steps):
            raise InvalidPlanError("Plan tool arguments must not contain secrets; use server-side secret configuration")
        dependencies = {step.step_id: set(step.depends_on) for step in plan.steps}
        for step_id, required in dependencies.items():
            if step_id in required or not required.issubset(known):
                raise InvalidPlanError("Plan contains a self or unknown dependency")

        visiting: set[UUID] = set()
        visited: set[UUID] = set()

        def visit(step_id: UUID) -> None:
            if step_id in visiting:
                raise InvalidPlanError("Plan dependencies contain a cycle")
            if step_id in visited:
                return
            visiting.add(step_id)
            for dependency in dependencies[step_id]:
                visit(dependency)
            visiting.remove(step_id)
            visited.add(step_id)

        for step_id in step_ids:
            visit(step_id)
        return plan


class Supervisor:
    """Coordinates planning only; execution is delegated to a separate runtime."""

    def __init__(self, planning_engine: PlanningEngine) -> None:
        self._planning_engine = planning_engine

    async def prepare(self, task: TaskRecord) -> TaskPlan:
        return await self._planning_engine.plan(task)

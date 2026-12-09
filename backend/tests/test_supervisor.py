import asyncio
import copy
from uuid import uuid4

import pytest
from pydantic import BaseModel, ConfigDict

from backend.app.planning import PlanStep, TaskPlan
from backend.app.supervisor import PlanTaskExecutor
from backend.app.tasking import TaskRecord
from backend.app.worker import TaskCancelled
from backend.app.tool_gateway import ApprovalRequired, RiskLevel, ToolGateway, ToolSpec


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: str


class EmptyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Tracker:
    def __init__(self):
        self.steps = 0
        self.tool_calls = 0

    def consume_step(self):
        self.steps += 1

    def consume_tool_call(self):
        self.tool_calls += 1


class Context:
    def __init__(self):
        self.tracker = Tracker()
        self.checkpoints = []
        self.cancelled_checks = 0

    def check_cancelled(self):
        self.cancelled_checks += 1

    def checkpoint(self, state):
        self.checkpoints.append(copy.deepcopy(state))


def make_task():
    return TaskRecord(goal="Research and compare", owner_id=uuid4(), workspace_id=uuid4())


@pytest.mark.asyncio
async def test_plan_executor_obeys_dependencies_and_checkpoints_each_step():
    task = make_task()
    first_id, second_id = uuid4(), uuid4()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Two-step research",
        steps=(
            PlanStep(step_id=first_id, title="Collect", objective="Collect evidence", tool_name="search", tool_arguments={"objective": "Collect evidence"}),
            PlanStep(step_id=second_id, title="Compare", objective="Compare evidence", tool_name="compare", tool_arguments={"objective": "Compare evidence"}, depends_on=(first_id,)),
        ),
    )
    calls = []
    gateway = ToolGateway()

    async def search(args):
        calls.append("search")
        return {"sources": 2}

    async def compare(args):
        calls.append("compare")
        return {"verified": True}

    gateway.register(ToolSpec(name="search", description="Search", risk=RiskLevel.READ_ONLY), SearchArguments, search)
    gateway.register(ToolSpec(name="compare", description="Compare", risk=RiskLevel.REVERSIBLE), SearchArguments, compare)
    context = Context()

    result = await PlanTaskExecutor(lambda *_: plan, gateway).execute(task, None, context)

    assert calls == ["search", "compare"]
    assert result["completed_steps"] == sorted([str(first_id), str(second_id)])
    assert len(context.checkpoints) == 2
    assert context.tracker.steps == 2
    assert context.tracker.tool_calls == 2


@pytest.mark.asyncio
async def test_plan_executor_resumes_from_completed_checkpoint_steps():
    task = make_task()
    first_id, second_id = uuid4(), uuid4()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Resume plan",
        steps=(
            PlanStep(step_id=first_id, title="First", objective="First", tool_name="first"),
            PlanStep(step_id=second_id, title="Second", objective="Second", tool_name="second", depends_on=(first_id,)),
        ),
    )
    calls = []
    gateway = ToolGateway()

    async def handler(name):
        async def invoke(_args):
            calls.append(name)
            return {"tool": name}
        return invoke

    gateway.register(ToolSpec(name="first", description="First", risk=RiskLevel.READ_ONLY), EmptyArguments, await handler("first"))
    gateway.register(ToolSpec(name="second", description="Second", risk=RiskLevel.READ_ONLY), EmptyArguments, await handler("second"))
    context = Context()

    result = await PlanTaskExecutor(lambda *_: plan, gateway).execute(
        task,
        {"completed_steps": [str(first_id)], "step_results": {str(first_id): {"tool": "first"}}},
        context,
    )

    assert calls == ["second"]
    assert result["completed_steps"] == sorted([str(first_id), str(second_id)])
    assert context.tracker.steps == 1


@pytest.mark.asyncio
async def test_plan_executor_never_executes_approval_required_step():
    task = make_task()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Sensitive plan",
        steps=(PlanStep(title="Deploy", objective="Deploy app", tool_name="deploy", requires_approval=True),),
    )
    calls = []
    gateway = ToolGateway()

    async def deploy(_args):
        calls.append("deployed")
        return {"ok": True}

    gateway.register(ToolSpec(name="deploy", description="Deploy", risk=RiskLevel.HIGH_IMPACT), EmptyArguments, deploy)
    with pytest.raises(ApprovalRequired):
        await PlanTaskExecutor(lambda *_: plan, gateway).execute(task, None, Context())
    assert calls == []


@pytest.mark.asyncio
async def test_plan_executor_rejects_unregistered_tool():
    task = make_task()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Unknown tool",
        steps=(PlanStep(title="Unknown", objective="Do work", tool_name="shell"),),
    )
    with pytest.raises(ValueError, match="unregistered tool"):
        await PlanTaskExecutor(lambda *_: plan, ToolGateway()).execute(task, None, Context())


@pytest.mark.asyncio
async def test_plan_executor_rejects_inconsistent_checkpoint_dependencies():
    task = make_task()
    first_id, second_id = uuid4(), uuid4()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Checkpoint validation",
        steps=(
            PlanStep(step_id=first_id, title="First", objective="First", tool_name="first"),
            PlanStep(step_id=second_id, title="Second", objective="Second", tool_name="second", depends_on=(first_id,)),
        ),
    )
    with pytest.raises(ValueError, match="before its dependencies"):
        await PlanTaskExecutor(lambda *_: plan, ToolGateway()).execute(
            task,
            {"completed_steps": [str(second_id)], "step_results": {str(second_id): {"ok": True}}},
            Context(),
        )


@pytest.mark.asyncio
async def test_plan_executor_cancels_in_flight_tool_when_owner_cancels_task():
    task = make_task()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Cancelable tool",
        steps=(PlanStep(title="Wait", objective="Wait for an external tool", tool_name="wait"),),
    )
    started = asyncio.Event()
    cancelled = asyncio.Event()
    gateway = ToolGateway()

    async def wait_for_release(_args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    gateway.register(
        ToolSpec(name="wait", description="Wait until cancelled", risk=RiskLevel.READ_ONLY, timeout_seconds=30),
        EmptyArguments,
        wait_for_release,
    )

    class OwnerCancellationContext(Context):
        def __init__(self):
            super().__init__()
            self.owner_cancelled = False

        def check_cancelled(self):
            super().check_cancelled()
            if self.owner_cancelled:
                raise TaskCancelled("Task was cancelled by its owner")

    context = OwnerCancellationContext()
    execution = asyncio.create_task(PlanTaskExecutor(lambda *_: plan, gateway).execute(task, None, context))
    await asyncio.wait_for(started.wait(), timeout=2)
    context.owner_cancelled = True
    with pytest.raises(TaskCancelled):
        await asyncio.wait_for(execution, timeout=3)
    assert cancelled.is_set()


class StepReferenceArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str


@pytest.mark.asyncio
async def test_supervisor_passes_only_completed_step_results_to_contextual_tools():
    task = make_task()
    first_id, second_id = uuid4(), uuid4()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Pass evidence between steps",
        steps=(
            PlanStep(step_id=first_id, title="Collect", objective="Collect evidence", tool_name="collect"),
            PlanStep(step_id=second_id, title="Compile", objective="Compile evidence", tool_name="compile", tool_arguments={"step_id": str(first_id)}, depends_on=(first_id,)),
        ),
    )
    gateway = ToolGateway()

    async def collect(_args):
        return {"sources": [{"citation": "[s1]"}]}

    async def compile(args, context):
        assert context["completed_step_ids"] == [str(first_id)]
        assert context["allowed_dependency_step_ids"] == [str(first_id)]
        assert context["task_goal"] == task.goal
        previous = context["step_results"][args["step_id"]]
        return {"citation_count": len(previous["sources"])}

    gateway.register(ToolSpec(name="collect", description="Collect", risk=RiskLevel.READ_ONLY), EmptyArguments, collect)
    gateway.register(ToolSpec(name="compile", description="Compile prior evidence", risk=RiskLevel.READ_ONLY), StepReferenceArguments, compile, contextual=True)
    result = await PlanTaskExecutor(lambda *_: plan, gateway).execute(task, None, Context())
    assert result["step_results"][str(second_id)] == {"citation_count": 1}


@pytest.mark.asyncio
async def test_supervisor_prunes_results_after_the_last_declared_consumer():
    task = make_task()
    first_id, second_id, third_id = uuid4(), uuid4(), uuid4()
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Bound dependency data",
        steps=(
            PlanStep(step_id=first_id, title="First", objective="First", tool_name="first"),
            PlanStep(step_id=second_id, title="Second", objective="Second", tool_name="second", tool_arguments={"step_id": str(first_id)}, depends_on=(first_id,)),
            PlanStep(step_id=third_id, title="Third", objective="Third", tool_name="third", tool_arguments={"step_id": str(second_id)}, depends_on=(second_id,)),
        ),
    )
    gateway = ToolGateway()

    async def first(_args):
        return {"payload": "first-result"}

    async def second(args, context):
        assert context["step_results"][args["step_id"]]["payload"] == "first-result"
        return {"payload": "second-result"}

    async def third(args, context):
        assert context["step_results"][args["step_id"]]["payload"] == "second-result"
        assert str(first_id) not in context["step_results"]
        return {"done": True}

    gateway.register(ToolSpec(name="first", description="First", risk=RiskLevel.READ_ONLY), EmptyArguments, first)
    gateway.register(ToolSpec(name="second", description="Second", risk=RiskLevel.READ_ONLY), StepReferenceArguments, second, contextual=True)
    gateway.register(ToolSpec(name="third", description="Third", risk=RiskLevel.READ_ONLY), StepReferenceArguments, third, contextual=True)
    context = Context()
    await PlanTaskExecutor(lambda *_: plan, gateway).execute(task, None, context)
    assert str(first_id) in context.checkpoints[0]["step_results"]
    assert str(first_id) not in context.checkpoints[1]["step_results"]
    assert str(second_id) in context.checkpoints[1]["step_results"]
    assert context.checkpoints[2]["step_results"] == {str(third_id): {"done": True}}

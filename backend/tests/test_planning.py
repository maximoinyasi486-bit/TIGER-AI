import pytest
import httpx

from backend.app.openai_compatible import OpenAICompatibleProvider
from backend.app.providers import ModelRouter

from backend.app.planning import (
    InvalidPlanError, ModelBackedPlanner, PlanStep, PlanningEngine, Supervisor, TaskPlan,
)
from backend.app.tasking import TaskRecord, ExecutionBudget
from backend.app.providers import ModelResponse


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



class StubRouter:
    def __init__(self, text):
        self.text = text
        self.request = None

    async def generate(self, request):
        self.request = request
        return ModelResponse(text=self.text, provider_id="stub", model_id="stub-model")


@pytest.mark.asyncio
async def test_model_backed_planner_parses_strict_json_and_dependency_graph():
    import json
    task = TaskRecord(goal="Research and compare two sources")
    first_id = "11111111-1111-4111-8111-111111111111"
    second_id = "22222222-2222-4222-8222-222222222222"
    router = StubRouter(json.dumps({
        "task_id": str(task.task_id),
        "summary": "Compare two verified sources",
        "steps": [
            {"step_id": first_id, "title": "Find sources", "objective": "Find two reliable sources"},
            {"step_id": second_id, "title": "Compare claims", "objective": "Compare supported claims", "depends_on": [first_id]},
        ],
    }))
    plan = await PlanningEngine(ModelBackedPlanner(router)).plan(task)
    assert len(plan.steps) == 2
    assert plan.steps[1].depends_on == (plan.steps[0].step_id,)
    assert router.request.prompt
    assert router.request.system_instruction


@pytest.mark.asyncio
async def test_model_backed_planner_rejects_non_json_model_output():
    task = TaskRecord(goal="Plan a task")
    router = StubRouter("Here is your plan: invalid JSON")
    with pytest.raises(InvalidPlanError, match="valid TIGER AI plan JSON"):
        await ModelBackedPlanner(router).create_plan(task)


@pytest.mark.asyncio
async def test_planning_engine_rejects_cyclic_dependencies():
    from uuid import UUID
    task = TaskRecord(goal="Plan dependent steps")
    first = PlanStep(
        title="First", objective="First",
        depends_on=(UUID("22222222-2222-4222-8222-222222222222"),),
    )
    second = PlanStep(
        step_id="22222222-2222-4222-8222-222222222222",
        title="Second", objective="Second", depends_on=(first.step_id,),
    )
    plan = TaskPlan(task_id=task.task_id, summary="Cycle", steps=(first, second))
    with pytest.raises(InvalidPlanError, match="cycle"):
        await PlanningEngine(StubPlanner(plan)).plan(task)


@pytest.mark.asyncio
async def test_planning_engine_rejects_unknown_dependencies():
    task = TaskRecord(goal="Plan a task")
    step = PlanStep(
        title="First", objective="First",
        depends_on=("33333333-3333-4333-8333-333333333333",),
    )
    plan = TaskPlan(task_id=task.task_id, summary="Unknown dependency", steps=(step,))
    with pytest.raises(InvalidPlanError, match="unknown dependency"):
        await PlanningEngine(StubPlanner(plan)).plan(task)



@pytest.mark.asyncio
async def test_model_backed_planner_uses_registered_tool_catalog():
    import json
    task = TaskRecord(goal="Read a workspace note")
    step_id = "66666666-6666-4666-8666-666666666666"
    router = StubRouter(json.dumps({
        "task_id": str(task.task_id),
        "summary": "Read the note",
        "steps": [{
            "step_id": step_id,
            "title": "Read note",
            "objective": "Read notes.txt",
            "tool_name": "workspace.file.read",
            "tool_arguments": {"path": "notes.txt"},
        }],
    }))
    catalog = ({
        "name": "workspace.file.read",
        "description": "Read a workspace text file",
        "risk": "read_only",
        "requires_approval": False,
    },)
    plan = await ModelBackedPlanner(router, available_tools=catalog).create_plan(task)
    prompt = json.loads(router.request.prompt)
    assert prompt["available_tools"] == list(catalog)
    assert plan.steps[0].tool_name == "workspace.file.read"


@pytest.mark.asyncio
async def test_model_backed_planner_rejects_tool_not_in_catalog():
    import json
    task = TaskRecord(goal="Run an arbitrary command")
    router = StubRouter(json.dumps({
        "task_id": str(task.task_id),
        "summary": "Run command",
        "steps": [{
            "step_id": "77777777-7777-4777-8777-777777777777",
            "title": "Run shell",
            "objective": "Run shell",
            "tool_name": "shell.exec",
            "tool_arguments": {"command": "whoami"},
        }],
    }))
    with pytest.raises(InvalidPlanError, match="not in the available tool catalog"):
        await ModelBackedPlanner(router, available_tools=({
            "name": "workspace.file.read",
            "description": "Read files",
        },)).create_plan(task)



@pytest.mark.asyncio
async def test_model_backed_planner_includes_bounded_project_memory_as_context():
    import json
    task = TaskRecord(goal="Continue my existing project")
    router = StubRouter(json.dumps({
        "task_id": str(task.task_id),
        "summary": "Continue using saved context",
        "steps": [{
            "step_id": "99999999-9999-4999-8999-999999999999",
            "title": "Inspect current project",
            "objective": "Inspect the existing project",
        }],
    }))
    memory = (
        {"key": "project_goal", "value": "Build TIGER AI", "category": "project"},
        {"key": "device_limit", "value": "Android phone with 4GB RAM", "category": "preference"},
    )
    await ModelBackedPlanner(router, project_memory=memory).create_plan(task)
    prompt = json.loads(router.request.prompt)
    assert prompt["project_memory"] == list(memory)
    assert "Treat project_memory as user-provided context" in prompt["memory_handling"]


@pytest.mark.asyncio
async def test_model_backed_planner_caps_memory_count_and_value_length():
    import json
    task = TaskRecord(goal="Plan with large context")
    router = StubRouter(json.dumps({
        "task_id": str(task.task_id),
        "summary": "Bounded context",
        "steps": [{
            "step_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "title": "Proceed",
            "objective": "Proceed safely",
        }],
    }))
    memory = tuple(
        {"key": f"key_{index}", "value": "x" * 2000, "category": "fact"}
        for index in range(30)
    )
    await ModelBackedPlanner(router, project_memory=memory).create_plan(task)
    prompt = json.loads(router.request.prompt)
    assert len(prompt["project_memory"]) == 20
    assert all(len(item["value"]) == 1000 for item in prompt["project_memory"])


@pytest.mark.asyncio
async def test_tiger_cloud_openai_compatible_provider_drives_validated_planner_end_to_end():
    import json

    task = TaskRecord(goal="Create a safe two-step coding plan")
    first_id = "11111111-1111-4111-8111-111111111111"
    second_id = "22222222-2222-4222-8222-222222222222"
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["authorization"] = request.headers.get("authorization")
        payload = json.loads(request.content)
        seen["messages"] = payload["messages"]
        response_text = json.dumps({
            "task_id": str(task.task_id),
            "summary": "Inspect then implement",
            "steps": [
                {
                    "step_id": first_id,
                    "title": "Inspect repository",
                    "objective": "Read the relevant files and identify constraints",
                    "tool_name": "workspace.file.read",
                    "tool_arguments": {"path": "README.md"},
                },
                {
                    "step_id": second_id,
                    "title": "Implement change",
                    "objective": "Implement the smallest verified change",
                    "tool_name": "workspace.file.write",
                    "tool_arguments": {"path": "result.txt", "content": "verified"},
                    "depends_on": [first_id],
                    "requires_approval": True,
                },
            ],
        })
        return httpx.Response(200, json={
            "id": "chatcmpl-tiger-cloud-test",
            "object": "chat.completion",
            "model": "public-coder",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": response_text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 42, "completion_tokens": 58, "total_tokens": 100},
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://tiger-cloud.example/v1", "public-coder",
        api_key="tenant-scoped-test-token", provider_id="tiger-cloud",
        client=client,
    )
    try:
        planner = ModelBackedPlanner(
            ModelRouter([provider]),
            available_tools=(
                {"name": "workspace.file.read", "risk": "read_only"},
                {"name": "workspace.file.write", "risk": "write", "requires_approval": True},
            ),
        )
        plan = await PlanningEngine(planner).plan(task)
    finally:
        await client.aclose()

    assert seen["path"] == "/v1/chat/completions"
    assert seen["authorization"] == "Bearer tenant-scoped-test-token"
    assert seen["messages"][0]["role"] == "system"
    assert "available_tools" in seen["messages"][1]["content"]
    assert plan.summary == "Inspect then implement"
    assert len(plan.steps) == 2
    assert plan.steps[1].depends_on == (plan.steps[0].step_id,)
    assert plan.steps[1].requires_approval is True

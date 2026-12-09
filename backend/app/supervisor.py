"""Dependency-aware plan execution through the typed tool gateway.

This adapter deliberately executes only registered tools. It does not grant
approval based on model output; approval-required steps stop before dispatch.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable
from uuid import UUID

from .planning import InvalidPlanError, PlanStep, TaskPlan
from .tasking import TaskRecord
from .tool_gateway import ApprovalRequired, RiskLevel, ToolGateway
from .workspace_files import WorkspaceFileService, register_workspace_file_tools
from .coding_tools import register_workspace_code_search_tool
from .validation_tools import register_workspace_code_validation_tool
from .symbol_tools import register_workspace_python_symbols_tool
from .sandbox_runner import DockerSandboxRunner, register_workspace_test_runner_tool
from .github_repository import register_github_repository_tools
from .document_files import register_workspace_document_tool
from .workspace_artifacts import WorkspaceArtifactStore, register_workspace_artifact_tools


PlanLoader = Callable[[UUID, UUID, UUID], TaskPlan]
ApprovalConsumer = Callable[[TaskRecord, PlanStep], bool]


class PlanTaskExecutor:
    """Execute a persisted plan as a bounded TaskExecutor implementation."""

    requires_persisted_plan = True

    def __init__(self, load_plan: PlanLoader, gateway: ToolGateway, consume_approval: ApprovalConsumer | None = None) -> None:
        self._load_plan = load_plan
        self._gateway = gateway
        self._consume_approval = consume_approval or (lambda _task, _step: False)

    async def execute(
        self,
        task: TaskRecord,
        checkpoint_state: dict[str, Any] | None,
        context: Any,
    ) -> dict[str, Any]:
        if task.owner_id is None or task.workspace_id is None:
            raise InvalidPlanError("Task must have an authenticated workspace owner")
        plan = self._load_plan(task.task_id, task.owner_id, task.workspace_id)
        if plan.task_id != task.task_id:
            raise InvalidPlanError("Persisted plan belongs to a different task")

        state = checkpoint_state or {}
        completed_raw = state.get("completed_steps", [])
        results_raw = state.get("step_results", {})
        if (
            not isinstance(completed_raw, list)
            or any(not isinstance(item, str) for item in completed_raw)
            or not isinstance(results_raw, dict)
        ):
            raise InvalidPlanError("Checkpoint contains invalid supervisor state")

        known = {str(step.step_id) for step in plan.steps}
        completed = set(completed_raw)
        approved_raw = state.get("approved_steps", [])
        if not isinstance(approved_raw, list) or any(not isinstance(item, str) for item in approved_raw):
            raise InvalidPlanError("Checkpoint contains invalid approval state")
        approved_steps = set(approved_raw)
        if not approved_steps.issubset(known):
            raise InvalidPlanError("Checkpoint contains an approval for an unknown plan step")
        if not completed.issubset(known) or not set(results_raw).issubset(completed):
            raise InvalidPlanError("Checkpoint step results must belong to completed plan steps")
        dependencies = {str(step.step_id): {str(dep) for dep in step.depends_on} for step in plan.steps}
        if any(not required.issubset(completed) for step_id, required in dependencies.items() if step_id in completed):
            raise InvalidPlanError("Checkpoint marks a step complete before its dependencies")
        required_results = {
            dependency
            for step in plan.steps
            if str(step.step_id) not in completed
            for dependency in dependencies[str(step.step_id)]
            if dependency in completed
        }
        if not required_results.issubset(set(results_raw)):
            raise InvalidPlanError("Checkpoint is missing results required by pending dependency steps")

        specs = {spec.name: spec for spec in self._gateway.describe()}
        pending = {step.step_id: step for step in plan.steps if str(step.step_id) not in completed}
        while pending:
            context.check_cancelled()
            ready = [
                step for step in pending.values()
                if all(str(dep) in completed for dep in step.depends_on)
            ]
            if not ready:
                raise InvalidPlanError("Plan cannot progress: dependencies are incomplete or cyclic")

            # Keep deterministic plan order among steps that are ready.
            step = next(candidate for candidate in plan.steps if candidate in ready)
            if not step.tool_name:
                raise InvalidPlanError(f"Plan step '{step.title}' does not name a registered tool")
            spec = specs.get(step.tool_name)
            if spec is None:
                raise InvalidPlanError(f"Plan requested unregistered tool '{step.tool_name}'")
            needs_approval = (
                step.requires_approval
                or spec.requires_approval
                or spec.risk is RiskLevel.HIGH_IMPACT
            )
            is_approved = self._consume_approval(task, step) if needs_approval else False
            if needs_approval and not is_approved:
                context.checkpoint({
                    "completed_steps": sorted(completed),
                    "step_results": results_raw,
                    "approved_steps": sorted(approved_steps),
                })
                raise ApprovalRequired(
                    f"Plan step '{step.title}' requires explicit user approval",
                    tool_name=step.tool_name,
                    step_id=str(step.step_id),
                    title=step.title,
                    arguments=step.tool_arguments,
                )

            context.tracker.consume_step()
            context.tracker.consume_tool_call()
            tool_task = asyncio.create_task(self._gateway.invoke(
                step.tool_name,
                step.tool_arguments,
                approved=is_approved,
                step_requires_approval=step.requires_approval,
                context={
                    "task_id": str(task.task_id),
                    "task_goal": task.goal,
                    "owner_id": str(task.owner_id),
                    "workspace_id": str(task.workspace_id),
                    "completed_step_ids": sorted(completed),
                    "allowed_dependency_step_ids": sorted(str(dep) for dep in step.depends_on),
                    "step_results": dict(results_raw),
                },
            ))
            try:
                # Poll persisted task state while a tool is running. Cancellation
                # propagates into the tool coroutine; adapters must cooperate with
                # asyncio cancellation and must not suppress CancelledError.
                while not tool_task.done():
                    await asyncio.wait({tool_task}, timeout=0.5)
                    if not tool_task.done():
                        context.check_cancelled()
                context.check_cancelled()
                result = await tool_task
            except BaseException:
                if not tool_task.done():
                    tool_task.cancel()
                    try:
                        await tool_task
                    except BaseException:
                        pass
                raise
            if not isinstance(result, dict):
                raise InvalidPlanError(f"Tool '{step.tool_name}' returned a non-object result")
            completed.add(str(step.step_id))
            results_raw[str(step.step_id)] = result
            pending.pop(step.step_id)
            # Keep only outputs still needed by a pending step. This bounds durable
            # checkpoints without losing any declared dependency data.
            required_results = {
                str(dependency)
                for pending_step in pending.values()
                for dependency in pending_step.depends_on
            }
            for completed_step_id in list(results_raw):
                if completed_step_id not in required_results and (pending or completed_step_id != str(step.step_id)):
                    results_raw.pop(completed_step_id, None)
            context.checkpoint({
                "completed_steps": sorted(completed),
                "step_results": results_raw,
                "approved_steps": sorted(approved_steps),
            })

        return {"summary": plan.summary, "completed_steps": sorted(completed), "step_results": results_raw}



def create_plan_task_executor(
    store: Any,
    gateway: ToolGateway,
    workspace_root: str | None = None,
) -> PlanTaskExecutor:
    """Build the executor with workspace file tools and one-time approvals wired."""
    file_tool_names = {
        "workspace.file.read",
        "workspace.file.list",
        "workspace.file.write",
    }
    registered_names = {spec.name for spec in gateway.describe()}
    if not file_tool_names.issubset(registered_names):
        if file_tool_names.intersection(registered_names):
            raise ValueError("Workspace file tools must be registered as a complete set")
        files = register_workspace_file_tools(gateway, workspace_root)
    else:
        files = WorkspaceFileService(workspace_root)
    if "coding.code.search" not in {spec.name for spec in gateway.describe()}:
        register_workspace_code_search_tool(gateway, files)
    registered_names = {spec.name for spec in gateway.describe()}
    if "coding.symbols.search" not in registered_names:
        register_workspace_python_symbols_tool(gateway, files)
    if "coding.code.validate" not in registered_names:
        register_workspace_code_validation_tool(gateway, files)
    if "coding.tests.run" not in registered_names:
        sandbox_runner = DockerSandboxRunner.from_env(files)
        if sandbox_runner is not None:
            register_workspace_test_runner_tool(gateway, sandbox_runner)
    if "github.repo.inspect" not in registered_names:
        register_github_repository_tools(gateway)
    artifacts = WorkspaceArtifactStore(files)
    register_workspace_document_tool(gateway, files, artifacts)
    register_workspace_artifact_tools(gateway, artifacts)
    return PlanTaskExecutor(
        lambda task_id, owner_id, workspace_id: store.get_plan(task_id, owner_id, workspace_id),
        gateway,
        lambda task, step: store.consume_approval(
            task.task_id,
            task.owner_id,
            task.workspace_id,
            step.step_id,
            step.tool_name,
            step.tool_arguments,
        ),
    )

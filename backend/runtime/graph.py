"""LangGraph orchestration for the Cyphenquial agent runtime.

Flow:
    plan -> dispatch -> (agent_step -> execute_calls -> [approval_wait] -> ...)
                      -> run_parallel (independent read-only tasks)
                      -> finalize

Every tool call still goes through ``ToolExecutor`` (schema validation, policy,
approval check, audit, sandbox). High/critical calls pause the graph with
``interrupt`` before any side effect happens.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import events
from .agent_core import (
    CORE_TOOLS,
    OllamaModelClient,
    ask_agent,
    compress_result,
    create_plan,
    get_executor,
    get_policy,
    select_tools,
    strip_reasoning,
    synthesize_final,
)
from .approvals import get_approval_store
from .policy import sanitize_object
from .schemas import Permission, RiskLevel, ToolContext, ToolResult, ToolStatus


class RunCancelled(Exception):
    """Raised inside graph nodes when the user cancels a run."""


class AgentState(TypedDict, total=False):
    run_id: str
    request: str
    workspace: str
    model: str
    forced_agent: Optional[str]
    max_tasks: int
    status: str
    plan: Dict[str, Any]
    task_order: List[str]
    tasks: Dict[str, Dict[str, Any]]
    current_task_id: Optional[str]
    parallel_ids: List[str]
    pending_calls: List[Dict[str, Any]]
    call_index: int
    pending_approval: Optional[Dict[str, Any]]
    available_tools: List[str]
    approved_ids: List[str]
    final_result: str
    error: Optional[str]
    next_node: str


def _emit(run_id: str, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
    payload = sanitize_object(data or {})
    events.publish(run_id, event_type, payload)
    try:
        from .runs import get_run_manager

        get_run_manager().apply_event(run_id, event_type, payload)
    except Exception:  # noqa: BLE001 - events must never break the graph
        pass


def _check_cancel(run_id: str) -> None:
    if events.is_cancelled(run_id):
        raise RunCancelled(run_id)


def _new_task(task: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": task["id"],
        "title": task.get("title") or task["id"],
        "description": task.get("description") or "",
        "agent": task.get("agent") or "coding",
        "dependencies": list(task.get("dependencies") or []),
        "required_tools": list(task.get("required_tools") or []),
        "expected_output": task.get("expected_output") or "",
        "risk": task.get("risk") or "low",
        "writes_files": bool(task.get("writes_files")),
        "status": "pending",
        "steps": [],
        "result": "",
        "attempts": 0,
        "tool_calls": 0,
    }


def _append_step(task: Dict[str, Any], kind: str, **fields: Any) -> None:
    step = {"step": len(task.get("steps") or []) + 1, "kind": kind, **fields}
    task.setdefault("steps", []).append(step)


def _approval_id(run_id: str, task_id: str, attempt: int, index: int, tool_name: str, args: Dict[str, Any]) -> str:
    raw = json.dumps(
        {"run": run_id, "task": task_id, "attempt": attempt, "index": index, "tool": tool_name,
         "args": sanitize_object(args)},
        sort_keys=True, default=str,
    )
    return "apr_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _tool_ctx(state: Dict[str, Any], profile_id: str, task_id: str, approved: set[str]) -> ToolContext:
    profile = get_policy().profile(profile_id)
    return ToolContext(
        workspace=state["workspace"],
        agent=profile.id,
        run_id=state["run_id"],
        task_id=task_id,
        permissions=set(profile.permissions),
        approved_ids=set(approved),
        network_enabled=True,
    )


def _task_summary(task: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": task["id"],
        "title": task["title"],
        "agent": task["agent"],
        "status": task["status"],
        "dependencies": task.get("dependencies") or [],
        "risk": task.get("risk") or "low",
        "writes_files": bool(task.get("writes_files")),
        "result": (task.get("result") or "")[:2000],
        "tool_calls": task.get("tool_calls", 0),
        "steps": len(task.get("steps") or []),
    }


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


async def plan_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    _emit(run_id, "run.started", {"request": state["request"], "model": state["model"], "forced_agent": state.get("forced_agent")})
    client = OllamaModelClient(model=state["model"])
    plan = await create_plan(
        client,
        state["request"],
        state["workspace"],
        int(state.get("max_tasks") or 8),
        state.get("forced_agent"),
    )
    tasks: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for raw in plan.get("tasks", []):
        task = _new_task(raw)
        tasks[task["id"]] = task
        order.append(task["id"])
    _emit(
        run_id,
        "plan.created",
        {
            "summary": plan.get("summary", ""),
            "tasks": [_task_summary(tasks[tid]) for tid in order],
        },
    )
    return {
        "status": "running",
        "plan": {"summary": plan.get("summary", ""), "tasks": plan.get("tasks", [])},
        "task_order": order,
        "tasks": tasks,
        "current_task_id": None,
        "parallel_ids": [],
        "pending_calls": [],
        "call_index": 0,
        "pending_approval": None,
        "approved_ids": [],
        "final_result": "",
        "error": None,
    }


def _parallel_eligible(task: Dict[str, Any], definitions: List[Any]) -> bool:
    if task.get("writes_files"):
        return False
    if task.get("agent") not in {"research", "reviewer", "planner"}:
        return False
    for definition in definitions:
        if definition.modifies_filesystem:
            return False
        if definition.risk not in {RiskLevel.LOW, RiskLevel.MEDIUM}:
            return False
        if Permission.NETWORK_ACCESS in definition.permissions:
            return False
    return True


async def dispatch_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    tasks = copy.deepcopy(state.get("tasks") or {})
    order = state.get("task_order") or []
    policy = get_policy()

    # Mark tasks whose dependencies failed/blocked as blocked.
    changed = True
    while changed:
        changed = False
        for tid in order:
            task = tasks[tid]
            if task["status"] != "pending":
                continue
            failed_deps = [dep for dep in task.get("dependencies") or [] if tasks.get(dep, {}).get("status") in {"failed", "blocked"}]
            if failed_deps:
                task["status"] = "blocked"
                task["result"] = f"Skipped because dependency task(s) {', '.join(failed_deps)} did not complete."
                _append_step(task, "error", text=task["result"], success=False)
                changed = True
                _emit(run_id, "task.blocked", _task_summary(task))

    ready = [
        tid for tid in order
        if tasks[tid]["status"] == "pending"
        and all(tasks.get(dep, {}).get("status") == "done" for dep in tasks[tid].get("dependencies") or [])
    ]
    if not ready:
        _emit(run_id, "plan.dispatch_finished", {})
        return {"tasks": tasks, "current_task_id": None, "parallel_ids": [], "next_node": "finalize"}

    eligible: List[str] = []
    for tid in ready[:4]:
        task = tasks[tid]
        definitions = select_tools(policy, task["agent"], task)
        if _parallel_eligible(task, definitions):
            eligible.append(tid)
    if len(eligible) >= 2:
        for tid in eligible:
            tasks[tid]["status"] = "running"
            tasks[tid]["attempts"] = 0
            tasks[tid]["steps"] = []
            _emit(run_id, "task.started", _task_summary(tasks[tid]))
        _emit(run_id, "tasks.parallel", {"task_ids": eligible})
        return {"tasks": tasks, "parallel_ids": eligible, "current_task_id": None, "next_node": "run_parallel"}

    tid = ready[0]
    task = tasks[tid]
    task["status"] = "running"
    task["attempts"] = 0
    task["steps"] = []
    _emit(run_id, "task.started", _task_summary(task))
    return {"tasks": tasks, "current_task_id": tid, "parallel_ids": [], "next_node": "agent_step"}


async def agent_step_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    tasks = copy.deepcopy(state.get("tasks") or {})
    tid = state.get("current_task_id")
    task = tasks.get(tid) if tid else None
    if task is None:
        return {"tasks": tasks, "current_task_id": None, "next_node": "dispatch"}

    policy = get_policy()
    profile = policy.profile(task["agent"])
    attempts = int(task.get("attempts") or 0)
    if attempts >= profile.max_steps:
        summary = f"Reached the step limit ({profile.max_steps} model steps) before the agent produced a final answer."
        _append_step(task, "error", text=summary, success=False)
        task["status"] = "failed"
        task["result"] = summary
        _emit(run_id, "task.failed", {**_task_summary(task), "error": summary})
        return {"tasks": tasks, "current_task_id": None, "pending_calls": [], "call_index": 0, "next_node": "dispatch"}

    definitions = select_tools(policy, task["agent"], task)
    available = [definition.name for definition in definitions]
    steps = task.get("steps") or []
    client = OllamaModelClient(model=state["model"])
    attempt = attempts + 1
    try:
        decision = await ask_agent(client, profile, state, task, definitions, steps, attempt)
    except RunCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - model/network boundary
        message = f"The model call failed: {sanitize_object(str(exc)) or exc.__class__.__name__}"
        _append_step(task, "error", text=message, success=False)
        task["attempts"] = attempt
        task["status"] = "failed"
        task["result"] = message
        _emit(run_id, "task.failed", {**_task_summary(task), "error": message})
        return {"tasks": tasks, "current_task_id": None, "pending_calls": [], "call_index": 0, "next_node": "dispatch"}

    _check_cancel(run_id)
    task["attempts"] = attempt
    if decision.thought:
        _append_step(task, "thought", text=sanitize_object(decision.thought[:1500]))
    calls = decision.calls[:3]
    if decision.done or not calls:
        summary = sanitize_object((decision.summary or decision.thought or "Task completed.")[:8000])
        _append_step(task, "done", text=summary, success=True)
        task["status"] = "done"
        task["result"] = summary
        _emit(run_id, "task.completed", _task_summary(task))
        return {
            "tasks": tasks, "current_task_id": None, "pending_calls": [], "call_index": 0,
            "pending_approval": None, "next_node": "dispatch",
        }

    _emit(
        run_id,
        "agent.decision",
        {"task_id": tid, "step": attempt, "thought": sanitize_object(decision.thought[:800]), "calls": [call.get("tool_name") for call in calls]},
    )
    return {
        "tasks": tasks,
        "available_tools": available,
        "pending_calls": calls,
        "call_index": 0,
        "pending_approval": None,
        "next_node": "execute_calls",
    }


async def execute_calls_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    tasks = copy.deepcopy(state.get("tasks") or {})
    tid = state.get("current_task_id")
    task = tasks.get(tid) if tid else None
    calls = state.get("pending_calls") or []
    index = int(state.get("call_index") or 0)
    if task is None or not calls:
        return {"tasks": tasks, "pending_calls": [], "call_index": 0, "pending_approval": None, "next_node": "agent_step"}

    available = set(state.get("available_tools") or [])
    approved = set(state.get("approved_ids") or [])
    executor = get_executor()
    store = get_approval_store()
    profile = get_policy().profile(task["agent"])

    while index < len(calls):
        _check_cancel(run_id)
        call = calls[index]
        name = str(call.get("tool_name") or "")
        raw_args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
        if name not in available:
            _append_step(
                task, "error",
                text=f"Tool '{name}' is not available for this task. Choose one of the listed tools.",
                tool_name=name, arguments=sanitize_object(raw_args), success=False,
            )
            index += 1
            continue

        call_id = _approval_id(run_id, tid, int(task.get("attempts") or 0), index, name, raw_args)
        ctx = _tool_ctx(state, profile.id, tid, approved)
        result: ToolResult = await executor.execute(name, raw_args, ctx, call_id=call_id)
        _check_cancel(run_id)

        if result.status == ToolStatus.APPROVAL_REQUIRED and result.approval is not None:
            approval = result.approval
            store.add(
                approval, kind="run", run_id=run_id, task_id=tid,
                extra={"step": index, "agent": profile.id},
                private={"tool_name": name, "arguments": raw_args, "workspace": state["workspace"], "agent": profile.id, "call_id": call_id},
            )
            _append_step(
                task, "approval",
                text=f"Approval requested for {name}: {approval.reason}",
                tool_name=name, arguments=sanitize_object(raw_args), success=None,
            )
            _emit(
                run_id, "approval.required",
                {
                    "approval_id": approval.approval_id, "run_id": run_id, "task_id": tid,
                    "tool_name": name, "risk": approval.risk.value, "reason": approval.reason,
                    "summary": approval.summary, "arguments": approval.arguments,
                    "permissions": [permission.value for permission in approval.permissions],
                    "agent": profile.id,
                },
            )
            return {
                "tasks": tasks, "call_index": index,
                "pending_approval": {"approval_id": approval.approval_id, "call": call, "index": index, "call_id": call_id},
                "status": "awaiting_approval", "next_node": "approval_wait",
            }

        task["tool_calls"] = int(task.get("tool_calls") or 0) + 1
        compressed = compress_result(result)
        _append_step(
            task, "tool",
            tool_name=name, arguments=sanitize_object(raw_args), result=compressed, success=result.success,
        )
        _emit(
            run_id, "tool.completed",
            {
                "task_id": tid, "tool_name": name, "success": result.success, "status": result.status.value,
                "execution_time_ms": result.metadata.execution_time_ms,
                "error": sanitize_object(result.error.model_dump()) if result.error else None,
            },
        )
        index += 1

    return {
        "tasks": tasks, "pending_calls": [], "call_index": 0, "pending_approval": None,
        "status": "running", "next_node": "agent_step",
    }


async def approval_wait_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    pending = state.get("pending_approval")
    if not pending:
        return {"next_node": "execute_calls"}
    _check_cancel(run_id)

    approval_id = pending["approval_id"]
    call = pending["call"]
    name = str(call.get("tool_name") or "")
    raw_args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
    store = get_approval_store()
    record = store.get(approval_id)
    payload = {
        "run_id": run_id,
        "approval_id": approval_id,
        "task_id": state.get("current_task_id"),
        "tool_name": name,
        "risk": (record or {}).get("approval", {}).get("risk", "high"),
        "reason": (record or {}).get("approval", {}).get("reason", "High-risk operation"),
        "summary": (record or {}).get("approval", {}).get("summary", name),
        "arguments": (record or {}).get("approval", {}).get("arguments", sanitize_object(raw_args)),
    }
    resume_value = interrupt(payload)
    _check_cancel(run_id)

    tasks = copy.deepcopy(state.get("tasks") or {})
    tid = state.get("current_task_id")
    task = tasks.get(tid) if tid else None
    if task is None:
        return {"tasks": tasks, "pending_approval": None, "next_node": "execute_calls"}

    decision = resume_value.get("decision") if isinstance(resume_value, dict) else None
    reason = resume_value.get("reason") if isinstance(resume_value, dict) else None
    record = store.get(approval_id)
    if record and record.get("status") == "pending":
        if decision in {"approve", "reject"}:
            try:
                store.resolve(approval_id, decision, reason)
            except (KeyError, ValueError):
                record = store.get(approval_id)
        record = store.get(approval_id)
    if record is not None:
        if record.get("decision") in {"approve", "reject"}:
            decision = record["decision"]
            reason = record.get("reason") or reason
    if decision not in {"approve", "reject"}:
        decision = "reject"
        reason = "No valid decision was recorded."

    approved = set(state.get("approved_ids") or [])
    index = int(pending.get("index") or 0)
    if decision == "approve":
        approved.add(approval_id)
        profile = get_policy().profile(task["agent"])
        ctx = _tool_ctx(state, profile.id, tid, approved)
        result: ToolResult = await get_executor().execute(name, raw_args, ctx, call_id=approval_id)
        _check_cancel(run_id)
        task["tool_calls"] = int(task.get("tool_calls") or 0) + 1
        compressed = compress_result(result)
        _append_step(
            task, "tool",
            tool_name=name, arguments=sanitize_object(raw_args), result=compressed, success=result.success,
        )
        store.update(
            approval_id,
            status="executed" if result.success else "failed",
            result=compressed,
            executed_at=time.time(),
        )
        _emit(
            run_id, "tool.completed",
            {
                "task_id": tid, "tool_name": name, "success": result.success, "status": result.status.value,
                "execution_time_ms": result.metadata.execution_time_ms,
                "error": sanitize_object(result.error.model_dump()) if result.error else None,
                "approval_id": approval_id, "approved": True,
            },
        )
        index += 1
    else:
        text = f"User rejected approval for {name}. Reason: {reason or 'no reason given'}"
        _append_step(task, "error", text=text, tool_name=name, arguments=sanitize_object(raw_args), success=False, approval_id=approval_id)
        _emit(
            run_id, "tool.rejected",
            {"task_id": tid, "tool_name": name, "approval_id": approval_id, "reason": reason},
        )
        index += 1

    return {
        "tasks": tasks, "approved_ids": sorted(approved), "pending_approval": None,
        "call_index": index, "status": "running", "next_node": "execute_calls",
    }


async def _run_readonly_task(run_id: str, state: AgentState, task: Dict[str, Any]) -> Dict[str, Any]:
    """Run one read-only task to completion without graph interrupts."""
    policy = get_policy()
    profile = policy.profile(task["agent"])
    client = OllamaModelClient(model=state["model"])
    definitions = select_tools(policy, task["agent"], task)
    available = {definition.name for definition in definitions}
    executor = get_executor()
    tid = task["id"]

    for attempt in range(1, profile.max_steps + 1):
        _check_cancel(run_id)
        task["attempts"] = attempt
        try:
            decision = await ask_agent(client, profile, state, task, definitions, task.get("steps") or [], attempt)
        except RunCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            message = f"The model call failed: {sanitize_object(str(exc)) or exc.__class__.__name__}"
            _append_step(task, "error", text=message, success=False)
            task["status"] = "failed"
            task["result"] = message
            _emit(run_id, "task.failed", {**_task_summary(task), "error": message})
            return task
        task["attempts"] = attempt
        if decision.thought:
            _append_step(task, "thought", text=sanitize_object(decision.thought[:1500]))
        calls = decision.calls[:3]
        if decision.done or not calls:
            summary = sanitize_object((decision.summary or decision.thought or "Task completed.")[:8000])
            _append_step(task, "done", text=summary, success=True)
            task["status"] = "done"
            task["result"] = summary
            _emit(run_id, "task.completed", _task_summary(task))
            return task
        for index, call in enumerate(calls):
            _check_cancel(run_id)
            name = str(call.get("tool_name") or "")
            raw_args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            if name not in available:
                _append_step(task, "error", text=f"Tool '{name}' is not available for this task.", tool_name=name, arguments=sanitize_object(raw_args), success=False)
                continue
            call_id = _approval_id(run_id, tid, attempt, index, name, raw_args)
            ctx = _tool_ctx(state, profile.id, tid, set())
            result: ToolResult = await executor.execute(name, raw_args, ctx, call_id=call_id)
            _check_cancel(run_id)
            if result.status == ToolStatus.APPROVAL_REQUIRED:
                message = f"Tool '{name}' unexpectedly required approval in a read-only parallel task."
                _append_step(task, "error", text=message, tool_name=name, success=False)
                task["status"] = "failed"
                task["result"] = message
                _emit(run_id, "task.failed", {**_task_summary(task), "error": message})
                return task
            task["tool_calls"] = int(task.get("tool_calls") or 0) + 1
            compressed = compress_result(result)
            _append_step(task, "tool", tool_name=name, arguments=sanitize_object(raw_args), result=compressed, success=result.success)
            _emit(
                run_id, "tool.completed",
                {
                    "task_id": tid, "tool_name": name, "success": result.success, "status": result.status.value,
                    "execution_time_ms": result.metadata.execution_time_ms,
                    "error": sanitize_object(result.error.model_dump()) if result.error else None,
                },
            )

    summary = f"Reached the step limit ({profile.max_steps} model steps) before the agent produced a final answer."
    _append_step(task, "error", text=summary, success=False)
    task["status"] = "failed"
    task["result"] = summary
    _emit(run_id, "task.failed", {**_task_summary(task), "error": summary})
    return task


async def run_parallel_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    ids = list(state.get("parallel_ids") or [])
    tasks = copy.deepcopy(state.get("tasks") or {})
    selected = [tasks[tid] for tid in ids if tid in tasks and tasks[tid]["status"] == "running"]
    if not selected:
        return {"tasks": tasks, "parallel_ids": [], "next_node": "dispatch"}
    base_state = copy.deepcopy(dict(state))
    outcomes = await asyncio.gather(
        *[_run_readonly_task(run_id, base_state, task) for task in selected],
        return_exceptions=True,
    )
    _check_cancel(run_id)
    for tid, outcome in zip(ids, outcomes):
        if isinstance(outcome, RunCancelled):
            raise outcome
        if isinstance(outcome, BaseException):
            task = tasks[tid]
            message = f"Parallel task failed: {sanitize_object(str(outcome)) or outcome.__class__.__name__}"
            _append_step(task, "error", text=message, success=False)
            task["status"] = "failed"
            task["result"] = message
            _emit(run_id, "task.failed", {**_task_summary(task), "error": message})
        else:
            tasks[tid] = outcome
    return {"tasks": tasks, "parallel_ids": [], "next_node": "dispatch"}


async def finalize_node(state: AgentState) -> Dict[str, Any]:
    run_id = state["run_id"]
    _check_cancel(run_id)
    tasks = state.get("tasks") or {}
    order = state.get("task_order") or []
    done = [tasks[tid] for tid in order if tasks.get(tid, {}).get("status") == "done"]
    failed = [tasks[tid] for tid in order if tasks.get(tid, {}).get("status") in {"failed", "blocked"}]

    if done:
        client = OllamaModelClient(model=state["model"])
        final = await synthesize_final(dict(state), done, failed, client)
    else:
        reasons = "; ".join(f"{task['title']}: {task.get('result', 'did not complete')[:300]}" for task in failed) or "No tasks were planned."
        final = f"The run could not complete any tasks. {reasons}"
    final = sanitize_object(str(final).strip() or "The run finished without output.")[:12000]
    status = "completed" if done else "failed"
    summary = {
        "status": status,
        "final_result": final,
        "done_tasks": [task["id"] for task in done],
        "failed_tasks": [task["id"] for task in failed],
    }
    _emit(run_id, "run.completed" if status == "completed" else "run.failed", summary)
    return {"status": status, "final_result": final, "next_node": "end"}


# ---------------------------------------------------------------------------
# Graph wiring
# ---------------------------------------------------------------------------


def _route_dispatch(state: AgentState) -> str:
    return state.get("next_node") or "finalize"


def _route_agent_step(state: AgentState) -> str:
    return state.get("next_node") or "dispatch"


def _route_execute_calls(state: AgentState) -> str:
    return "approval_wait" if state.get("pending_approval") else "agent_step"


def _route_approval_wait(state: AgentState) -> str:
    return "execute_calls"


def _route_parallel(state: AgentState) -> str:
    return "dispatch"


def _route_finalize(state: AgentState) -> str:
    return END


_graph: Any = None
_checkpointer: Any = None


def build_graph() -> Any:
    global _graph, _checkpointer
    if _graph is not None:
        return _graph
    builder = StateGraph(AgentState)
    builder.add_node("plan", plan_node)
    builder.add_node("dispatch", dispatch_node)
    builder.add_node("agent_step", agent_step_node)
    builder.add_node("execute_calls", execute_calls_node)
    builder.add_node("approval_wait", approval_wait_node)
    builder.add_node("run_parallel", run_parallel_node)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "plan")
    builder.add_edge("plan", "dispatch")
    builder.add_conditional_edges(
        "dispatch", _route_dispatch,
        {"agent_step": "agent_step", "run_parallel": "run_parallel", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "agent_step", _route_agent_step,
        {"execute_calls": "execute_calls", "dispatch": "dispatch"},
    )
    builder.add_conditional_edges(
        "execute_calls", _route_execute_calls,
        {"approval_wait": "approval_wait", "agent_step": "agent_step"},
    )
    builder.add_conditional_edges(
        "approval_wait", _route_approval_wait,
        {"execute_calls": "execute_calls"},
    )
    builder.add_conditional_edges(
        "run_parallel", _route_parallel,
        {"dispatch": "dispatch"},
    )
    builder.add_edge("finalize", END)
    _checkpointer = MemorySaver()
    _graph = builder.compile(checkpointer=_checkpointer)
    return _graph


def get_checkpointer() -> Any:
    build_graph()
    return _checkpointer


def reset_graph_for_tests() -> Any:
    global _graph, _checkpointer
    _graph = None
    _checkpointer = None
    return build_graph()

"""Agent graph, approvals, cancellation and API integration tests."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable, Dict

import httpx
import pytest

from backend.main import app
from backend.runtime import agent_core, graph, runs
from backend.runtime.events import get_bus


def install_fake_model(monkeypatch, plan: Dict[str, Any], agent_decision: Callable[[str, int, str], Dict[str, Any]]):
    class FakeModelClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def complete(self, system: str, user: str, *, json_mode: bool = True, max_tokens: int = 1000) -> str:
            if "Planner Agent" in system:
                return json.dumps(plan)
            if "Orchestrator Agent" in system:
                return "Synthesized final answer."
            task_match = re.search(r"Current task \[(.*?)\]", user)
            step_match = re.search(r"decision step (\d+) of", user)
            task_id = task_match.group(1) if task_match else "t1"
            step = int(step_match.group(1)) if step_match else 1
            return json.dumps(agent_decision(user, step, task_id))

    monkeypatch.setattr(graph, "OllamaModelClient", FakeModelClient)


async def wait_for_status(manager, run_id: str, statuses: set[str], timeout: float = 5.0) -> Dict[str, Any]:
    deadline = asyncio.get_running_loop().time() + timeout
    detail = await manager.get_run(run_id)
    while detail["status"] not in statuses:
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"Run {run_id} did not reach {statuses}; last status={detail['status']} error={detail.get('error')}")
        await asyncio.sleep(0.02)
        detail = await manager.get_run(run_id)
    return detail


def one_task_plan(agent: str = "coding", tools: list[str] | None = None, title: str = "Do the task") -> Dict[str, Any]:
    return {
        "summary": "A single task plan.",
        "tasks": [{
            "id": "t1", "title": title, "description": "Carry out the user request.",
            "agent": agent, "dependencies": [], "required_tools": tools or [],
            "expected_output": "A clear result", "risk": "medium",
        }],
    }


@pytest.mark.asyncio
async def test_run_executes_tools_and_completes(runtime, monkeypatch):
    manager, workspace = runtime["manager"], runtime["workspace"]
    install_fake_model(monkeypatch, one_task_plan("research", ["search_workspace"]), lambda user, step, tid: (
        {"thought": "search", "done": False, "calls": [{"tool_name": "search_workspace", "arguments": {"query": "hello world"}}]}
        if step == 1 else
        {"thought": "finalize", "done": True, "summary": "Found hello world in hello.txt.", "calls": []}
    ))
    started = manager.start_run(request="Find hello", workspace=str(workspace), model="fake", max_tasks=2)
    run_id = started["run_id"]
    detail = await wait_for_status(manager, run_id, {"completed", "failed", "cancelled"})
    assert detail["status"] == "completed", detail
    assert detail["final_result"] == "Synthesized final answer."
    assert detail["counts"]["done"] == 1
    assert detail["tasks"][0]["status"] == "done"
    assert detail["tasks"][0]["tool_calls"] == 1
    kinds = [step["kind"] for step in detail["tasks"][0]["steps"]]
    assert kinds == ["thought", "tool", "thought", "done"]
    events = [event["type"] for event in get_bus(run_id).snapshot()]
    assert events[0] == "run.queued" and events[1] == "run.started"
    assert "plan.created" in events and "tool.completed" in events and events[-1] == "run.completed"
    assert get_bus(run_id).closed

    audit = runtime["audit"].recent(50)
    assert any(event["event"] == "tool.result" and event.get("run_id") == run_id for event in audit)


@pytest.mark.asyncio
async def test_run_pauses_for_approval_and_resumes(runtime, monkeypatch):
    manager, workspace = runtime["manager"], runtime["workspace"]
    target = workspace / "hello.txt"
    install_fake_model(monkeypatch, one_task_plan("coding", ["delete_file"]), lambda user, step, tid: (
        {"thought": "delete", "done": False, "calls": [{"tool_name": "delete_file", "arguments": {"path": "hello.txt"}}]}
        if step == 1 else
        {"thought": "done", "done": True, "summary": "Removed hello.txt.", "calls": []}
    ))

    # Approve path
    started = manager.start_run(request="Delete hello.txt", workspace=str(workspace), model="fake")
    run_id = started["run_id"]
    detail = await wait_for_status(manager, run_id, {"awaiting_approval", "completed", "failed"})
    assert detail["status"] == "awaiting_approval", detail
    assert target.exists()
    pending = detail["pending_approval"]
    assert pending and pending["approval"]["tool_name"] == "delete_file"
    approval_id = pending["approval_id"]

    decision = await manager.decide_approval(approval_id, "approve", "go ahead")
    assert decision["accepted"] is True
    detail = await wait_for_status(manager, run_id, {"completed", "failed", "cancelled"})
    assert detail["status"] == "completed", detail
    assert not target.exists()
    assert detail["approvals"][0]["status"] == "executed"
    kinds = [step["kind"] for step in detail["tasks"][0]["steps"]]
    assert kinds == ["thought", "approval", "tool", "thought", "done"]

    # Reject path (recreate the file first)
    target.write_text("hello again\n", encoding="utf-8")
    started = manager.start_run(request="Delete hello.txt again", workspace=str(workspace), model="fake")
    run_id = started["run_id"]
    detail = await wait_for_status(manager, run_id, {"awaiting_approval", "completed", "failed"})
    assert detail["status"] == "awaiting_approval"
    approval_id = detail["pending_approval"]["approval_id"]
    await manager.decide_approval(approval_id, "reject", "keep the file")
    detail = await wait_for_status(manager, run_id, {"completed", "failed", "cancelled"})
    assert detail["status"] == "completed", detail
    assert target.exists()
    assert detail["approvals"][0]["status"] == "rejected"
    assert any(step["kind"] == "error" and "rejected" in step["text"].lower() for step in detail["tasks"][0]["steps"])
    # A decided approval cannot be decided twice.
    with pytest.raises(runs.RunStateError):
        await manager.decide_approval(approval_id, "approve", "too late")


@pytest.mark.asyncio
async def test_cancel_run_while_awaiting_approval(runtime, monkeypatch):
    manager, workspace = runtime["manager"], runtime["workspace"]
    install_fake_model(monkeypatch, one_task_plan("coding", ["delete_file"]), lambda user, step, tid: {
        "thought": "delete", "done": False, "calls": [{"tool_name": "delete_file", "arguments": {"path": "hello.txt"}}]
    })
    started = manager.start_run(request="Delete hello.txt", workspace=str(workspace), model="fake")
    run_id = started["run_id"]
    detail = await wait_for_status(manager, run_id, {"awaiting_approval", "completed", "failed"})
    assert detail["status"] == "awaiting_approval"
    approval_id = detail["pending_approval"]["approval_id"]

    cancelled = await manager.cancel_run(run_id)
    assert cancelled["status"] == "cancelled"
    assert cancelled["approvals"][0]["status"] == "cancelled"
    assert (workspace / "hello.txt").exists()
    events = [event["type"] for event in get_bus(run_id).snapshot()]
    assert events[-1] == "run.cancelled"
    with pytest.raises(runs.RunStateError):
        await manager.decide_approval(approval_id, "approve", "after cancel")


@pytest.mark.asyncio
async def test_independent_readonly_tasks_run_in_parallel(runtime, monkeypatch):
    manager, workspace = runtime["manager"], runtime["workspace"]
    plan = {
        "summary": "Two independent research tasks.",
        "tasks": [
            {"id": "t1", "title": "Check docs", "description": "Read README", "agent": "research",
             "dependencies": [], "required_tools": ["read_file"], "expected_output": "Summary"},
            {"id": "t2", "title": "Search code", "description": "Search code", "agent": "research",
             "dependencies": [], "required_tools": ["search_code"], "expected_output": "Summary"},
        ],
    }
    install_fake_model(monkeypatch, plan, lambda user, step, tid: {
        "thought": "done", "done": True, "summary": f"Finished {tid}.", "calls": []
    })
    started = manager.start_run(request="Research both", workspace=str(workspace), model="fake", max_tasks=4)
    run_id = started["run_id"]
    detail = await wait_for_status(manager, run_id, {"completed", "failed", "cancelled"})
    assert detail["status"] == "completed", detail
    assert detail["counts"]["done"] == 2
    events = [event["type"] for event in get_bus(run_id).snapshot()]
    assert "tasks.parallel" in events
    assert events.index("tasks.parallel") < events.index("task.completed")


@pytest.mark.asyncio
async def test_api_tools_approvals_and_runs(runtime, monkeypatch):
    manager, workspace = runtime["manager"], runtime["workspace"]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        info = await client.get("/api/runtime/info")
        assert info.status_code == 200 and info.json()["tool_count"] >= 80

        tools = await client.get("/api/tools", params={"agent": "coding"})
        assert tools.status_code == 200
        names = {tool["name"] for tool in tools.json()["tools"]}
        assert "run_command" in names and "create_docx" not in names

        agents = await client.get("/api/agents")
        assert agents.status_code == 200 and agents.json()["count"] == 7

        ws_arg = str(workspace)
        created = await client.post("/api/tools/execute", json={
            "tool_name": "create_file", "arguments": {"path": "api-note.txt", "content": "hello"}, "agent": "coding", "workspace": ws_arg,
        })
        assert created.status_code == 200
        assert created.json()["status"] == "ok"
        assert (workspace / "api-note.txt").read_text() == "hello"

        # Direct caller cannot self-approve via an approval_id in the body.
        first = await client.post("/api/tools/execute", json={
            "tool_name": "delete_file", "arguments": {"path": "api-note.txt"}, "agent": "coding",
            "approval_id": "apr_forged_approval", "workspace": ws_arg,
        })
        body = first.json()
        assert body["status"] == "approval_required"
        approval_id = body["approval_id"]
        assert approval_id != "apr_forged_approval"
        assert (workspace / "api-note.txt").exists()

        wrong = await client.post(f"/api/approvals/{approval_id}", json={"approval_id": "apr_other", "decision": "approve"})
        assert wrong.status_code == 400

        rejected = await client.post(f"/api/approvals/{approval_id}", json={"approval_id": approval_id, "decision": "reject"})
        assert rejected.status_code == 200 and rejected.json()["approval"]["status"] == "rejected"
        assert (workspace / "api-note.txt").exists()

        second = await client.post("/api/tools/execute", json={
            "tool_name": "delete_file", "arguments": {"path": "api-note.txt"}, "agent": "coding", "workspace": ws_arg,
        })
        approval_id = second.json()["approval_id"]
        approved = await client.post(f"/api/approvals/{approval_id}", json={"approval_id": approval_id, "decision": "approve"})
        assert approved.status_code == 200
        assert approved.json()["approval"]["status"] == "executed"
        assert approved.json()["result"]["success"] is True
        assert not (workspace / "api-note.txt").exists()

        # Agent run through the HTTP API (with a fake planning/agent model).
        install_fake_model(monkeypatch, one_task_plan("research", ["list_directory"]), lambda user, step, tid: (
            {"thought": "list", "done": False, "calls": [{"tool_name": "list_directory", "arguments": {"path": "."}}]}
            if step == 1 else {"thought": "done", "done": True, "summary": "Listed files.", "calls": []}
        ))
        started = await client.post("/api/agent/run", json={
            "request": "List workspace files", "workspace": str(workspace), "model": "fake-model", "max_tasks": 2,
        })
        assert started.status_code == 202
        run_id = started.json()["run_id"]
        deadline = asyncio.get_running_loop().time() + 5
        detail = started.json()
        while detail["status"] not in {"completed", "failed", "cancelled"}:
            assert asyncio.get_running_loop().time() < deadline
            await asyncio.sleep(0.02)
            detail = (await client.get(f"/api/runs/{run_id}")).json()
        assert detail["status"] == "completed", detail
        assert detail["tasks"][0]["tool_calls"] == 1

        events = await client.get(f"/api/runs/{run_id}/events", params={"follow": "false"})
        assert events.status_code == 200
        assert events.json()["events"][-1]["type"] == "run.completed"

        listing = await client.get("/api/runs")
        assert listing.status_code == 200 and any(run["run_id"] == run_id for run in listing.json()["runs"])

        audit = await client.get("/api/audit", params={"run_id": run_id})
        assert audit.status_code == 200 and audit.json()["count"] >= 1

        missing = await client.get("/api/runs/run_missing")
        assert missing.status_code == 404
        bad_workspace = await client.post("/api/agent/run", json={
            "request": "x", "workspace": "/", "model": "fake-model",
        })
        assert bad_workspace.status_code == 400

        schema = (await client.get("/openapi.json")).json()["paths"]
        for path in ("/health", "/models", "/chat", "/pull", "/search", "/api/tools", "/api/agent/run"):
            assert path in schema

"""FastAPI router for the agent runtime.

Mounted under ``/api`` and included by ``backend.main`` without touching the
existing ``/health``, ``/models``, ``/chat``, ``/pull`` and ``/search`` routes.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from . import events
from .agent_core import get_executor, get_policy
from .approvals import get_approval_store
from .audit import get_audit
from .policy import AGENT_PROFILES
from .registry import get_registry
from .runs import RunNotFound, RunStateError, get_run_manager
from .schemas import (
    AgentRunRequest,
    ApprovalResponse,
    ToolExecuteRequest,
    ToolStatus,
)
from .workspace import WorkspaceError

router = APIRouter(prefix="/api", tags=["runtime"])

MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")
RUN_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _workspace(requested: str):
    try:
        return get_policy().allowed_workspace(requested or ".")
    except WorkspaceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_agent(agent_id: Optional[str]) -> Optional[str]:
    if agent_id is None or agent_id == "":
        return None
    if agent_id not in AGENT_PROFILES:
        raise HTTPException(status_code=400, detail=f"Unknown agent: {agent_id}")
    return agent_id


def _agent_public(agent_id: str) -> Dict[str, Any]:
    policy = get_policy()
    profile = AGENT_PROFILES[agent_id]
    visible = policy.visible_tools(agent_id)
    return {
        "id": profile.id,
        "name": profile.name,
        "description": profile.description,
        "permissions": sorted(permission.value for permission in profile.permissions),
        "max_steps": profile.max_steps,
        "tool_count": len(visible),
        "tools": [definition.name for definition in visible],
        "categories": sorted({definition.category.value for definition in visible}),
    }


# ---------------------------------------------------------------------------
# Catalog / info
# ---------------------------------------------------------------------------


@router.get("/runtime/info")
async def runtime_info() -> Dict[str, Any]:
    registry = get_registry()
    policy = get_policy()
    roots = [str(root) for root in policy.workspace_roots]
    root = policy.workspace_roots[0] if policy.workspace_roots else Path.cwd().resolve()
    categories: Dict[str, int] = {}
    for definition in registry.list():
        categories[definition.category.value] = categories.get(definition.category.value, 0) + 1
    workspace_info: Dict[str, Any] = {"root": str(root), "allowed_roots": roots, "name": root.name}
    try:
        from .tools.code import _project_info
        from .workspace import Workspace

        ws = Workspace.open(root)
        workspace_info.update(_project_info(ws, root))
    except Exception:  # noqa: BLE001 - best effort info
        pass
    return {
        "name": "Cyphenquial Agent Runtime",
        "version": "0.1.0",
        "workspace": workspace_info,
        "tool_count": len(registry.list()),
        "category_counts": categories,
        "agents": [_agent_public(agent_id) for agent_id in AGENT_PROFILES],
        "pending_approvals": len(get_approval_store().pending()),
    }


@router.get("/tools")
async def list_tools(category: Optional[str] = None, agent: Optional[str] = None) -> Dict[str, Any]:
    agent_id = _require_agent(agent)
    registry = get_registry()
    policy = get_policy()
    if agent_id:
        definitions = policy.visible_tools(agent_id)
    else:
        definitions = registry.list()
    if category:
        definitions = [definition for definition in definitions if definition.category.value == category]
    catalog = []
    for definition in definitions:
        item = definition.public_dict()
        if agent_id is None:
            item["agents"] = [
                pid for pid in AGENT_PROFILES
                if policy.tool_allowed_for_agent(pid, definition)
            ]
        catalog.append(item)
    catalog.sort(key=lambda item: (item["category"], item["name"]))
    return {"tools": catalog, "count": len(catalog)}


@router.get("/agents")
async def list_agents() -> Dict[str, Any]:
    return {"agents": [_agent_public(agent_id) for agent_id in AGENT_PROFILES], "count": len(AGENT_PROFILES)}


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str) -> Dict[str, Any]:
    _require_agent(agent_id)
    return _agent_public(agent_id)


# ---------------------------------------------------------------------------
# Direct tool execution
# ---------------------------------------------------------------------------


@router.post("/tools/execute")
async def execute_tool(req: ToolExecuteRequest) -> Dict[str, Any]:
    ws = _workspace(req.workspace)
    agent_id = _require_agent(req.agent) or "coding"
    policy = get_policy()
    executor = get_executor()
    # Direct callers can NEVER self-approve: any approval_id in the request is
    # ignored. High/critical calls only execute after POST /api/approvals/{id}.
    ctx = policy.context_for(agent_id, str(ws.root))
    result = await executor.execute(req.tool_name, req.arguments, ctx, call_id=None)
    payload = result.model_dump(mode="json")
    if result.status == ToolStatus.APPROVAL_REQUIRED and result.approval is not None:
        store = get_approval_store()
        record = store.add(
            result.approval,
            kind="tool",
            extra={"agent": agent_id, "workspace": str(ws.root)},
            private={
                "tool_name": req.tool_name,
                "arguments": req.arguments,
                "workspace": str(ws.root),
                "agent": agent_id,
            },
        )
        payload["approval"] = record["approval"]
        payload["approval_id"] = record["approval_id"]
    return payload


# ---------------------------------------------------------------------------
# Agent runs
# ---------------------------------------------------------------------------


@router.post("/agent/run", status_code=202)
@router.post("/runs", status_code=202)
async def start_agent_run(req: AgentRunRequest) -> Dict[str, Any]:
    agent_id = _require_agent(req.agent)
    model = (req.model or "").strip()
    if not model:
        raise HTTPException(status_code=400, detail="Choose a model before starting a run.")
    if not MODEL_RE.match(model):
        raise HTTPException(status_code=400, detail="Invalid model name.")
    request_text = req.request.strip()
    if not request_text:
        raise HTTPException(status_code=400, detail="Enter a request for the agent.")
    ws = _workspace(req.workspace)
    manager = get_run_manager()
    return manager.start_run(
        request=request_text,
        workspace=str(ws.root),
        model=model,
        forced_agent=agent_id,
        max_tasks=req.max_tasks,
    )


@router.get("/runs")
async def list_runs(limit: int = Query(default=50, ge=1, le=200)) -> Dict[str, Any]:
    runs = await get_run_manager().list_runs(limit=limit)
    return {"runs": runs, "count": len(runs)}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> Dict[str, Any]:
    try:
        return await get_run_manager().get_run(run_id)
    except RunNotFound as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


@router.get("/runs/{run_id}/events")
async def run_events(
    run_id: str,
    after_seq: int = Query(default=0, ge=0),
    follow: bool = Query(default=True),
) -> Any:
    manager = get_run_manager()
    try:
        await manager.get_run(run_id, refresh=False)
    except RunNotFound as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc
    bus = events.get_bus(run_id)

    if not follow:
        detail = await manager.get_run(run_id, refresh=False)
        return {"events": bus.events(after_seq), "status": detail["status"]}

    async def stream():
        last = after_seq
        while True:
            pending = bus.events(last)
            for event in pending:
                last = event["seq"]
                import json

                yield f"data: {json.dumps(event, default=str)}\n\n"
            detail = await manager.get_run(run_id, refresh=False)
            if detail["status"] in {"completed", "failed", "cancelled"} and not bus.events(last):
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=RUN_SSE_HEADERS)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> Dict[str, Any]:
    try:
        return await get_run_manager().cancel_run(run_id)
    except RunNotFound as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------


@router.get("/approvals")
async def list_approvals(
    status: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None),
    run_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    items = get_approval_store().list(status=status, kind=kind)
    if run_id:
        items = [item for item in items if item.get("run_id") == run_id]
    return {"approvals": items, "count": len(items)}


@router.post("/approvals/{approval_id}")
async def decide_approval(approval_id: str, body: ApprovalResponse) -> Dict[str, Any]:
    if body.approval_id != approval_id:
        raise HTTPException(status_code=400, detail="approval_id in the body does not match the URL.")
    manager = get_run_manager()
    try:
        return await manager.decide_approval(approval_id, body.decision, body.reason)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Approval not found.") from exc
    except RunStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


@router.get("/audit")
async def audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    event: Optional[str] = Query(default=None),
    run_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    items = get_audit().recent(limit=500, event_type=event)
    if run_id:
        items = [item for item in items if item.get("run_id") == run_id]
    items = items[-limit:]
    return {"events": items, "count": len(items)}

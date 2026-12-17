"""Run manager: starts/resumes/cancels agent graph runs and serves snapshots."""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from langgraph.types import Command

from . import events
from .agent_core import compress_result, get_executor, get_policy
from .approvals import get_approval_store
from .audit import get_audit
from .graph import AgentState, RunCancelled, build_graph
from .policy import sanitize_object

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}

_APPROVAL_FIELDS_PUBLIC = (
    "approval_id", "kind", "status", "approval", "run_id", "task_id",
    "decision", "reason", "created_at", "decided_at", "result", "extra",
)


class RunNotFound(KeyError):
    pass


class RunStateError(ValueError):
    pass


def _public_approval(record: Dict[str, Any]) -> Dict[str, Any]:
    return {key: record.get(key) for key in _APPROVAL_FIELDS_PUBLIC if key in record}


class RunManager:
    def __init__(self) -> None:
        self._runs: Dict[str, Dict[str, Any]] = {}
        self._active: Dict[str, asyncio.Task[Any]] = {}
        self._lock = threading.RLock()
        self._audit = get_audit()

    # -- record helpers ----------------------------------------------------
    def _config(self, run_id: str) -> Dict[str, Any]:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": 120}

    def _set(self, run_id: str, **fields: Any) -> Dict[str, Any]:
        with self._lock:
            record = self._runs[run_id]
            record.update(fields)
            record["updated_at"] = time.time()
            return record

    def _get(self, run_id: str) -> Dict[str, Any]:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFound(run_id)
            return record

    def _approvals_for_run(self, run_id: str) -> List[Dict[str, Any]]:
        store = get_approval_store()
        return [_public_approval(item) for item in store.list() if item.get("run_id") == run_id]

    async def _refresh(self, run_id: str) -> Dict[str, Any]:
        record = self._get(run_id)
        if record["status"] == "cancelled":
            return record
        try:
            graph = build_graph()
            snapshot = await graph.aget_state(self._config(run_id))
            values = dict(snapshot.values or {}) if snapshot else {}
        except Exception:  # noqa: BLE001 - snapshot is best effort
            return record
        if not values:
            return record
        updates: Dict[str, Any] = {}
        if "plan" in values and values.get("plan"):
            updates["plan"] = values["plan"]
        if "task_order" in values:
            updates["task_order"] = values.get("task_order") or []
        if "tasks" in values:
            updates["tasks"] = values.get("tasks") or {}
        if "current_task_id" in values:
            updates["current_task_id"] = values.get("current_task_id")
        if "final_result" in values:
            updates["final_result"] = values.get("final_result") or record.get("final_result") or ""
        if "error" in values and values.get("error"):
            updates["error"] = values.get("error")
        state_status = values.get("status")
        active = run_id in self._active and not self._active[run_id].done()
        if (
            not record.get("_exception")
            and state_status in {"running", "awaiting_approval", "completed", "failed"}
            and record["status"] != "cancelled"
        ):
            if not active or state_status in {"completed", "failed"}:
                updates["status"] = state_status
        if updates:
            self._set(run_id, **updates)
        return record

    def _append_live_step(self, run_id: str, task_id: Optional[str], step: Dict[str, Any], limit: int = 80) -> None:
        """Append a step to a task while the graph is still executing.

        The checkpointer snapshot is only readable when the graph yields, so
        these event-derived steps keep `/api/runs/{id}` live during a long
        agent step. They are replaced by the authoritative state on refresh.
        """
        if not task_id:
            return
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            task = (record.get("tasks") or {}).get(task_id)
            if task is None:
                return
            steps = list(task.get("steps") or [])
            steps.append(step)
            if len(steps) > limit:
                steps = steps[-limit:]
            task["steps"] = steps
            record["updated_at"] = time.time()

    def _update_live_task(self, run_id: str, task_id: Optional[str], **fields: Any) -> None:
        if not task_id:
            return
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            task = (record.get("tasks") or {}).get(task_id)
            if task is None:
                return
            task.update(fields)
            record["updated_at"] = time.time()

    def apply_event(self, run_id: str, event_type: str, data: Dict[str, Any]) -> None:
        """Update the lightweight run record from graph events (live status)."""
        with self._lock:
            if run_id not in self._runs:
                return
        if event_type == "run.started":
            self._set(run_id, status="running")
        elif event_type == "plan.created":
            summaries = data.get("tasks", []) or []
            with self._lock:
                record = self._runs.get(run_id)
                if record is None:
                    return
                existing = record.get("tasks") or {}
                tasks: Dict[str, Dict[str, Any]] = {}
                order: List[str] = []
                for summary in summaries:
                    tid = summary.get("id")
                    if not tid:
                        continue
                    previous = existing.get(tid) or {}
                    tasks[tid] = {
                        "id": tid,
                        "title": summary.get("title", ""),
                        "description": summary.get("description", previous.get("description", "")),
                        "agent": summary.get("agent", ""),
                        "dependencies": summary.get("dependencies") or [],
                        "required_tools": summary.get("required_tools") or previous.get("required_tools") or [],
                        "expected_output": summary.get("expected_output", previous.get("expected_output", "")),
                        "risk": summary.get("risk") or "low",
                        "writes_files": bool(summary.get("writes_files")),
                        "status": summary.get("status") or "pending",
                        "steps": previous.get("steps") or [],
                        "result": summary.get("result") or previous.get("result") or "",
                        "attempts": previous.get("attempts", 1),
                        "tool_calls": summary.get("tool_calls", previous.get("tool_calls", 0)),
                    }
                    order.append(tid)
                record["plan"] = {"summary": data.get("summary", ""), "tasks": summaries}
                record["tasks"] = tasks
                record["task_order"] = order
                record["updated_at"] = time.time()
        elif event_type == "task.started":
            self._update_live_task(run_id, data.get("id"), status="running")
            self._set(run_id, current_task_id=data.get("id"))
        elif event_type == "task.completed":
            self._update_live_task(
                run_id,
                data.get("id"),
                status="done",
                result=data.get("result") or "",
                tool_calls=data.get("tool_calls", 0),
            )
        elif event_type == "task.failed":
            error_text = str(data.get("error") or data.get("result") or "Task failed.")
            self._update_live_task(
                run_id,
                data.get("id"),
                status="failed",
                result=error_text[:2000],
                tool_calls=data.get("tool_calls", 0),
            )
            self._append_live_step(
                run_id,
                data.get("id"),
                {"step": 0, "kind": "error", "text": error_text, "success": False},
            )
        elif event_type == "task.blocked":
            self._update_live_task(
                run_id,
                data.get("id"),
                status="blocked",
                result=data.get("result") or "",
            )
        elif event_type == "agent.decision":
            thought = str(data.get("thought") or "").strip()
            calls = data.get("calls") or []
            if thought or calls:
                text = thought
                if calls:
                    suffix = "Tool calls: " + ", ".join(str(name) for name in calls)
                    text = f"{thought}\n{suffix}" if thought else suffix
                self._append_live_step(
                    run_id,
                    data.get("task_id"),
                    {
                        "step": int(data.get("step") or 0),
                        "kind": "thought",
                        "text": text[:1500],
                        "success": None,
                    },
                )
        elif event_type == "tool.completed":
            success = bool(data.get("success"))
            tool_name = data.get("tool_name")
            error = data.get("error") or None
            self._append_live_step(
                run_id,
                data.get("task_id"),
                {
                    "step": 0,
                    "kind": "tool",
                    "text": "" if success else f"{tool_name} failed.",
                    "tool_name": tool_name,
                    "arguments": None,
                    "result": error if error is not None else {
                        "status": data.get("status"),
                        "execution_time_ms": data.get("execution_time_ms"),
                    },
                    "success": success,
                },
            )
            with self._lock:
                record = self._runs.get(run_id)
                task = ((record or {}).get("tasks") or {}).get(data.get("task_id") or "")
                if task is not None:
                    task["tool_calls"] = int(task.get("tool_calls") or 0) + 1
        elif event_type == "tool.rejected":
            self._append_live_step(
                run_id,
                data.get("task_id"),
                {
                    "step": 0,
                    "kind": "error",
                    "text": f"Rejected approval for {data.get('tool_name')}: {data.get('reason') or 'no reason given'}",
                    "tool_name": data.get("tool_name"),
                    "success": False,
                },
            )
        elif event_type == "approval.required":
            self._set(run_id, status="awaiting_approval")
            self._append_live_step(
                run_id,
                data.get("task_id"),
                {
                    "step": 0,
                    "kind": "approval",
                    "text": f"Approval requested for {data.get('tool_name')}: {data.get('reason') or ''}".strip(),
                    "tool_name": data.get("tool_name"),
                    "arguments": data.get("arguments"),
                    "success": None,
                },
            )
        elif event_type == "approval.resolved":
            if data.get("decision") == "approve":
                self._set(run_id, status="running")
        elif event_type == "run.completed":
            self._set(run_id, status="completed", final_result=data.get("final_result", ""), current_task_id=None)
            events.close_bus(run_id)
        elif event_type == "run.failed":
            if not self._get(run_id).get("_exception"):
                self._set(run_id, status="failed", final_result=data.get("final_result", ""), current_task_id=None)
            events.close_bus(run_id)
        elif event_type == "run.cancelled":
            self._set(run_id, status="cancelled", current_task_id=None)
            events.close_bus(run_id)

    def _task_list(self, record: Dict[str, Any]) -> List[Dict[str, Any]]:
        tasks = record.get("tasks") or {}
        order = record.get("task_order") or list(tasks)
        return [sanitize_object(tasks[tid]) for tid in order if tid in tasks]

    def _detail(self, record: Dict[str, Any]) -> Dict[str, Any]:
        run_id = record["run_id"]
        tasks = self._task_list(record)
        plan = record.get("plan") or {}
        return {
            "run_id": run_id,
            "status": record["status"],
            "request": record["request"],
            "workspace": record["workspace"],
            "model": record["model"],
            "agent": record.get("forced_agent"),
            "max_tasks": record.get("max_tasks"),
            "created_at": record["created_at"],
            "updated_at": record["updated_at"],
            "plan": plan,
            "tasks": tasks,
            "current_task_id": record.get("current_task_id"),
            "final_result": record.get("final_result") or "",
            "error": record.get("error"),
            "approvals": self._approvals_for_run(run_id),
            "pending_approval": next((item for item in self._approvals_for_run(run_id) if item["status"] == "pending"), None),
            "event_count": len(events.get_bus(run_id).snapshot()),
            "counts": {
                "total": len(tasks),
                "done": sum(1 for task in tasks if task.get("status") == "done"),
                "failed": sum(1 for task in tasks if task.get("status") in {"failed", "blocked"}),
                "running": sum(1 for task in tasks if task.get("status") == "running"),
                "pending": sum(1 for task in tasks if task.get("status") == "pending"),
            },
        }

    def _summary(self, record: Dict[str, Any]) -> Dict[str, Any]:
        detail = self._detail(record)
        return {
            "run_id": detail["run_id"],
            "status": detail["status"],
            "request": detail["request"][:300],
            "workspace": detail["workspace"],
            "model": detail["model"],
            "agent": detail["agent"],
            "created_at": detail["created_at"],
            "updated_at": detail["updated_at"],
            "plan_summary": (detail.get("plan") or {}).get("summary", ""),
            "counts": detail["counts"],
            "final_result": detail["final_result"][:600],
            "pending_approval": detail["pending_approval"],
        }

    # -- lifecycle ---------------------------------------------------------
    def start_run(
        self,
        *,
        request: str,
        workspace: str,
        model: str,
        forced_agent: Optional[str] = None,
        max_tasks: int = 8,
    ) -> Dict[str, Any]:
        run_id = "run_" + uuid.uuid4().hex[:16]
        now = time.time()
        record: Dict[str, Any] = {
            "run_id": run_id,
            "status": "queued",
            "request": request.strip(),
            "workspace": workspace,
            "model": model.strip(),
            "forced_agent": forced_agent,
            "max_tasks": max(1, min(int(max_tasks or 8), 8)),
            "created_at": now,
            "updated_at": now,
            "plan": {"summary": "", "tasks": []},
            "task_order": [],
            "tasks": {},
            "current_task_id": None,
            "final_result": "",
            "error": None,
        }
        with self._lock:
            self._runs[run_id] = record
        bus = events.get_bus(run_id)
        bus.publish("run.queued", sanitize_object({"request": record["request"], "workspace": workspace, "model": record["model"], "agent": forced_agent}))
        self._audit.log("run.queued", {"workspace": workspace, "model": model, "agent": forced_agent}, run_id=run_id)
        initial_state: AgentState = {
            "run_id": run_id,
            "request": record["request"],
            "workspace": workspace,
            "model": record["model"],
            "forced_agent": forced_agent,
            "max_tasks": record["max_tasks"],
            "status": "queued",
            "approved_ids": [],
        }
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError as exc:  # pragma: no cover - API always has a loop
            raise RunStateError("Runs must be started from an async context.") from exc
        task = loop.create_task(self._execute_initial(run_id, initial_state))
        self._active[run_id] = task
        return self._detail(record)

    async def _execute_initial(self, run_id: str, initial_state: AgentState) -> None:
        try:
            graph = build_graph()
            await graph.ainvoke(initial_state, self._config(run_id))
            await self._after_graph_step(run_id)
        except RunCancelled:
            self._mark_cancelled(run_id, "Run cancelled.")
        except asyncio.CancelledError:
            if self._get(run_id)["status"] != "cancelled":
                self._mark_cancelled(run_id, "Run cancelled.")
            raise
        except Exception as exc:  # noqa: BLE001 - background boundary
            self._mark_failed(run_id, sanitize_object(str(exc)) or exc.__class__.__name__)
        finally:
            current = asyncio.current_task()
            if self._active.get(run_id) is current:
                self._active.pop(run_id, None)

    async def _execute_resume(self, run_id: str, payload: Dict[str, Any]) -> None:
        try:
            graph = build_graph()
            await graph.ainvoke(Command(resume=payload), self._config(run_id))
            await self._after_graph_step(run_id)
        except RunCancelled:
            self._mark_cancelled(run_id, "Run cancelled.")
        except asyncio.CancelledError:
            if self._get(run_id)["status"] != "cancelled":
                self._mark_cancelled(run_id, "Run cancelled.")
            raise
        except Exception as exc:  # noqa: BLE001
            self._mark_failed(run_id, sanitize_object(str(exc)) or exc.__class__.__name__)
        finally:
            current = asyncio.current_task()
            if self._active.get(run_id) is current:
                self._active.pop(run_id, None)

    async def _after_graph_step(self, run_id: str) -> None:
        record = await self._refresh(run_id)
        if record["status"] not in TERMINAL_STATUSES:
            bus = events.get_bus(run_id)
            if record["status"] == "awaiting_approval":
                pass  # bus stays open while waiting for a human decision
            # If the graph returned without completing and without an
            # interrupt, surface that rather than leaving the run "running".
            try:
                graph = build_graph()
                snapshot = await graph.aget_state(self._config(run_id))
                has_interrupt = bool(getattr(snapshot, "next", ())) or bool((snapshot.values or {}).get("__interrupt__"))
                if not getattr(snapshot, "next", ()) and record["status"] not in {"awaiting_approval"} and not has_interrupt:
                    if record["status"] == "running":
                        self._mark_failed(run_id, "The graph stopped without producing a final result.")
            except Exception:  # noqa: BLE001
                del bus
        else:
            events.close_bus(run_id)

    def _mark_failed(self, run_id: str, message: str) -> None:
        record = self._get(run_id)
        if record["status"] in {"cancelled"}:
            return
        if record["status"] == "completed":
            return
        self._set(run_id, status="failed", error=message, _exception=True)
        events.publish(run_id, "run.failed", sanitize_object({"status": "failed", "final_result": record.get("final_result") or "", "error": message}))
        events.close_bus(run_id)
        self._audit.log("run.failed", {"error": message}, run_id=run_id)

    def _mark_cancelled(self, run_id: str, reason: str) -> None:
        try:
            record = self._get(run_id)
        except RunNotFound:
            return
        if record["status"] == "cancelled":
            return
        self._set(run_id, status="cancelled", error=reason)
        events.publish(run_id, "run.cancelled", {"run_id": run_id, "reason": reason})
        events.close_bus(run_id)
        self._audit.log("run.cancelled", {"reason": reason}, run_id=run_id)

    async def resume_run(self, run_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        record = self._get(run_id)
        if record["status"] in TERMINAL_STATUSES:
            raise RunStateError(f"Run {run_id} is already {record['status']}.")
        if run_id in self._active and not self._active[run_id].done():
            raise RunStateError(f"Run {run_id} is currently executing.")
        self._set(run_id, status="running", error=None)
        loop = asyncio.get_running_loop()
        task = loop.create_task(self._execute_resume(run_id, payload))
        self._active[run_id] = task
        return self._detail(self._get(run_id))

    # -- approvals ---------------------------------------------------------
    async def decide_approval(self, approval_id: str, decision: str, reason: Optional[str]) -> Dict[str, Any]:
        if decision not in {"approve", "reject"}:
            raise RunStateError("decision must be 'approve' or 'reject'.")
        store = get_approval_store()
        record = store.get(approval_id)
        if record is None:
            raise KeyError(approval_id)
        if record["status"] != "pending":
            raise RunStateError(f"Approval {approval_id} is already {record['status']}.")
        kind = record.get("kind")
        if kind == "run":
            run_id = record.get("run_id")
            if not run_id:
                raise RunStateError("Approval is missing its run id.")
            run_record = self._get(run_id)
            if run_record["status"] in TERMINAL_STATUSES:
                store.resolve(approval_id, "reject", reason or "Run is no longer active.", status="cancelled")
                raise RunStateError(f"Run {run_id} is already {run_record['status']}.")
            if self._is_active(run_id):
                # The graph may still be unwinding towards its interrupt; give
                # that a brief moment to finish before resuming it.
                await self._wait_inactive(run_id)
            if self._is_active(run_id):
                raise RunStateError(f"Run {run_id} is currently executing.")
            if self._get(run_id)["status"] in TERMINAL_STATUSES:
                store.resolve(approval_id, "reject", reason or "Run is no longer active.", status="cancelled")
                raise RunStateError(f"Run {run_id} is no longer active.")
            resolved = store.resolve(approval_id, decision, reason)
            self._audit.log(
                "approval.decided",
                {"approval_id": approval_id, "decision": decision, "reason": reason, "kind": "run"},
                run_id=run_id,
            )
            events.publish(
                run_id, "approval.resolved",
                {"approval_id": approval_id, "decision": decision, "reason": reason, "status": resolved["status"]},
            )
            payload = {"approval_id": approval_id, "decision": decision, "reason": reason}
            await self.resume_run(run_id, payload)
            return {"approval": _public_approval(store.get(approval_id) or {}), "accepted": True, "run_id": run_id}

        # Direct tool approval: execute inside this request if approved.
        approval = record.get("approval") or {}
        private = store.get_private(approval_id) or {}
        resolved = store.resolve(approval_id, decision, reason)
        self._audit.log(
            "approval.decided",
            {"approval_id": approval_id, "decision": decision, "reason": reason, "kind": kind},
        )
        if decision == "reject":
            return {"approval": _public_approval(store.get(approval_id) or {}), "result": None}
        tool_name = private.get("tool_name") or approval.get("tool_name")
        arguments = private.get("arguments") if isinstance(private.get("arguments"), dict) else approval.get("arguments") or {}
        workspace = private.get("workspace") or approval.get("workspace")
        agent_id = private.get("agent") or approval.get("agent") or "coding"
        if not tool_name or not workspace:
            store.update(approval_id, status="failed", result={"success": False, "error": "Approval record is incomplete."})
            raise RunStateError("Approval record is incomplete.")
        try:
            ctx = get_policy().context_for(agent_id, workspace, run_id=None, task_id=None)
            ctx.approved_ids = {approval_id}
            result = await get_executor().execute(tool_name, arguments, ctx, call_id=approval_id)
            compressed = compress_result(result)
            store.update(
                approval_id,
                status="executed" if result.success else "failed",
                result=compressed,
                executed_at=time.time(),
            )
            return {
                "approval": _public_approval(store.get(approval_id) or {}),
                "result": result.model_dump(mode="json"),
            }
        except Exception as exc:  # noqa: BLE001
            message = sanitize_object(str(exc)) or exc.__class__.__name__
            store.update(approval_id, status="failed", result={"success": False, "error": message})
            raise

    # -- queries / control -------------------------------------------------
    def _is_active(self, run_id: str) -> bool:
        task = self._active.get(run_id)
        return task is not None and not task.done()

    async def _wait_inactive(self, run_id: str, timeout: float = 1.5) -> None:
        task = self._active.get(run_id)
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
            pass

    async def get_run(self, run_id: str, refresh: bool = True) -> Dict[str, Any]:
        self._get(run_id)
        # Do not read the checkpointer concurrently while a graph task is
        # actively executing; snapshots are synced when it yields/finishes.
        if refresh and not self._is_active(run_id):
            await self._refresh(run_id)
        return self._detail(self._get(run_id))

    async def list_runs(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            records = list(self._runs.values())
        records.sort(key=lambda item: item["created_at"], reverse=True)
        result: List[Dict[str, Any]] = []
        for record in records[: max(1, min(limit, 200))]:
            if not self._is_active(record["run_id"]):
                await self._refresh(record["run_id"])
            result.append(self._summary(self._get(record["run_id"])))
        return result

    async def cancel_run(self, run_id: str) -> Dict[str, Any]:
        record = self._get(run_id)
        if record["status"] in TERMINAL_STATUSES:
            return self._detail(record)
        events.request_cancel(run_id)
        # Cancel any pending approvals belonging to this run.
        store = get_approval_store()
        for item in store.list(status="pending"):
            if item.get("run_id") == run_id:
                try:
                    store.resolve(item["approval_id"], "reject", "Run cancelled by user.", status="cancelled")
                except (KeyError, ValueError):
                    pass
                events.publish(
                    run_id, "approval.resolved",
                    {"approval_id": item["approval_id"], "decision": "reject", "reason": "Run cancelled by user.", "status": "cancelled"},
                )
        task = self._active.get(run_id)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._mark_cancelled(run_id, "Run cancelled by user.")
        return self._detail(self._get(run_id))


_manager: Optional[RunManager] = None


def get_run_manager() -> RunManager:
    global _manager
    if _manager is None:
        _manager = RunManager()
    return _manager


def reset_run_manager_for_tests() -> RunManager:
    global _manager
    _manager = RunManager()
    return _manager

"""Central execution lifecycle for every tool call.

Agent requests -> registry -> schema validation -> policy -> approval ->
sandbox/handler -> result validation -> sanitization -> audit -> agent.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, ValidationError

from .audit import AuditLogger, get_audit
from .policy import PolicyEngine, sanitize_object
from .registry import ToolRegistry
from .sandbox import DockerSandbox
from .schemas import (
    ExecutionMetadata,
    Preflight,
    RiskLevel,
    ToolContext,
    ToolDefinition,
    ToolError,
    ToolResult,
    ToolStatus,
)


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: PolicyEngine,
        audit: Optional[AuditLogger] = None,
        sandbox: Optional[DockerSandbox] = None,
    ):
        self.registry = registry
        self.policy = policy
        self.audit = audit or get_audit()
        self.sandbox = sandbox or DockerSandbox(self.audit)

    def _validate(
        self, definition: ToolDefinition, raw_args: Dict[str, Any]
    ) -> Tuple[Optional[BaseModel], Optional[ToolError]]:
        try:
            return definition.input_schema.model_validate(raw_args or {}), None
        except ValidationError as exc:
            details = [
                {"loc": ".".join(str(part) for part in err.get("loc", [])), "msg": err.get("msg", "")}
                for err in exc.errors()[:8]
            ]
            return None, ToolError(
                code="invalid_arguments",
                message=f"Invalid arguments for {definition.name}.",
                details={"errors": details},
            )

    def preflight(
        self,
        tool_name: str,
        raw_args: Dict[str, Any],
        ctx: ToolContext,
        call_id: Optional[str] = None,
    ) -> Tuple[Optional[ToolDefinition], Optional[BaseModel], Preflight]:
        definition = self.registry.get(tool_name)
        if definition is None:
            error = ToolError(code="unknown_tool", message=f"Unknown tool: {tool_name}")
            return None, None, Preflight(
                allowed=False, requires_approval=False, risk=RiskLevel.LOW,
                reason=error.message, error=error,
            )
        args, validation_error = self._validate(definition, raw_args)
        if validation_error or args is None:
            return definition, None, Preflight(
                allowed=False, requires_approval=False, risk=definition.risk,
                reason=validation_error.message if validation_error else "Invalid arguments.",
                error=validation_error,
            )
        decision = self.policy.evaluate(definition, args, ctx, call_id=call_id)
        return definition, args, decision

    async def execute(
        self,
        tool_name: str,
        raw_args: Dict[str, Any],
        ctx: ToolContext,
        call_id: Optional[str] = None,
    ) -> ToolResult:
        started_at = datetime.now(timezone.utc).isoformat()
        started = time.perf_counter()
        definition = self.registry.get(tool_name)
        metadata = ExecutionMetadata(
            started_at=started_at,
            workspace=ctx.workspace,
            agent=ctx.agent,
            tool_name=tool_name,
            risk=definition.risk if definition else RiskLevel.LOW,
            approval_id=call_id,
        )
        self.audit.log(
            "tool.request",
            {"arguments": raw_args},
            tool=tool_name,
            agent=ctx.agent,
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            workspace=ctx.workspace,
        )

        definition, args, decision = self.preflight(tool_name, raw_args, ctx, call_id=call_id)
        if definition is None or args is None or not decision.allowed:
            error = decision.error or ToolError(code="denied", message=decision.reason or "Tool call denied.")
            metadata.execution_time_ms = int((time.perf_counter() - started) * 1000)
            metadata.risk = decision.risk
            result = ToolResult(
                success=False,
                tool_name=tool_name,
                status=ToolStatus.DENIED if error.code in {"permission_denied", "tool_not_allowed", "path_outside_workspace", "invalid_workspace"} or definition is not None else ToolStatus.ERROR,
                error=error,
                metadata=metadata,
            )
            self.audit.log("tool.denied", {"error": error.model_dump()}, tool=tool_name, agent=ctx.agent, run_id=ctx.run_id)
            return result

        metadata.risk = decision.risk
        metadata.approval_id = decision.approval.approval_id if decision.approval else None
        if decision.requires_approval and decision.approval is not None:
            approved = decision.approval.approval_id in ctx.approved_ids
            if not approved:
                metadata.execution_time_ms = int((time.perf_counter() - started) * 1000)
                result = ToolResult(
                    success=False,
                    tool_name=tool_name,
                    status=ToolStatus.APPROVAL_REQUIRED,
                    error=ToolError(
                        code="approval_required",
                        message=decision.approval.reason,
                    ),
                    metadata=metadata,
                    approval=decision.approval,
                )
                self.audit.log(
                    "tool.approval_required",
                    {"approval": decision.approval.model_dump()},
                    tool=tool_name, agent=ctx.agent, run_id=ctx.run_id,
                )
                return result

        try:
            outcome = definition.handler(ctx, args)
            if inspect.isawaitable(outcome):
                outcome = await asyncio.wait_for(outcome, timeout=definition.timeout_seconds)
            # Validate that results can be serialized and sanitize secrets.
            safe_result = sanitize_object(outcome)
            json.dumps(safe_result, default=str)
        except asyncio.TimeoutError:
            metadata.execution_time_ms = int((time.perf_counter() - started) * 1000)
            error = ToolError(
                code="timeout",
                message=f"{tool_name} timed out after {definition.timeout_seconds:.0f}s.",
            )
            self.audit.log("tool.timeout", {"error": error.model_dump()}, tool=tool_name, agent=ctx.agent, run_id=ctx.run_id)
            return ToolResult(success=False, tool_name=tool_name, status=ToolStatus.ERROR, error=error, metadata=metadata)
        except Exception as exc:  # noqa: BLE001 - structured boundary
            metadata.execution_time_ms = int((time.perf_counter() - started) * 1000)
            message = sanitize_object(str(exc)) or exc.__class__.__name__
            error = ToolError(code=exc.__class__.__name__.lower(), message=str(message))
            self.audit.log(
                "tool.error",
                {"error": error.model_dump()},
                tool=tool_name, agent=ctx.agent, run_id=ctx.run_id,
            )
            return ToolResult(success=False, tool_name=tool_name, status=ToolStatus.ERROR, error=error, metadata=metadata)

        metadata.execution_time_ms = int((time.perf_counter() - started) * 1000)
        result_payload = safe_result
        success = True
        # Tools may explicitly report a logical failure through {"success": False}.
        if isinstance(safe_result, dict) and safe_result.get("success") is False:
            success = False
        result = ToolResult(
            success=success,
            tool_name=tool_name,
            status=ToolStatus.OK if success else ToolStatus.ERROR,
            result=result_payload,
            error=None if success else ToolError(code="tool_failed", message="The tool reported an unsuccessful result."),
            metadata=metadata,
        )
        self.audit.log(
            "tool.result",
            {"success": success, "status": result.status.value, "execution_time_ms": metadata.execution_time_ms},
            tool=tool_name, agent=ctx.agent, run_id=ctx.run_id, task_id=ctx.task_id,
        )
        return result


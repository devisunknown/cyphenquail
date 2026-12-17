"""Core schemas for the Cyphenquial tool runtime.

Everything that crosses the agent/tool/API boundary is validated with Pydantic.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, Type

from pydantic import BaseModel, ConfigDict, Field


class Permission(str, Enum):
    FILESYSTEM_READ = "filesystem.read"
    FILESYSTEM_WRITE = "filesystem.write"
    FILESYSTEM_DELETE = "filesystem.delete"
    TERMINAL_EXECUTE = "terminal.execute"
    TERMINAL_INSTALL = "terminal.install"
    GIT_READ = "git.read"
    GIT_WRITE = "git.write"
    DOCUMENT_CREATE = "document.create"
    DOCUMENT_MODIFY = "document.modify"
    NETWORK_ACCESS = "network.access"
    EXTERNAL_API_ACCESS = "external_api.access"
    SECRETS_READ = "secrets.read"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


RISK_ORDER = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}


class ToolCategory(str, Enum):
    FILESYSTEM = "filesystem"
    CODE = "code"
    TERMINAL = "terminal"
    DOCUMENTS = "documents"
    PROJECTS = "projects"
    SEARCH = "search"
    TESTING = "testing"
    GIT = "git"
    SYSTEM = "system"
    WEB = "web"


class ToolStatus(str, Enum):
    OK = "ok"
    ERROR = "error"
    DENIED = "denied"
    APPROVAL_REQUIRED = "approval_required"


class ToolError(BaseModel):
    code: str
    message: str
    details: Optional[Dict[str, Any]] = None


class ApprovalRequest(BaseModel):
    approval_id: str
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    risk: RiskLevel
    permissions: List[Permission] = Field(default_factory=list)
    reason: str
    summary: str
    workspace: str
    agent: str
    task_id: Optional[str] = None


class ApprovalDecision(BaseModel):
    approval_id: str
    decision: str = Field(pattern="^(approve|reject)$")
    reason: Optional[str] = None


class ExecutionMetadata(BaseModel):
    execution_time_ms: int = 0
    started_at: str = ""
    workspace: str = ""
    agent: str = ""
    tool_name: str = ""
    risk: RiskLevel = RiskLevel.LOW
    approval_id: Optional[str] = None
    truncated: bool = False


class ToolResult(BaseModel):
    success: bool
    tool_name: str
    status: ToolStatus = ToolStatus.OK
    result: Any = None
    error: Optional[ToolError] = None
    metadata: ExecutionMetadata = Field(default_factory=ExecutionMetadata)
    approval: Optional[ApprovalRequest] = None


class ToolContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    workspace: str
    agent: str = "orchestrator"
    run_id: Optional[str] = None
    task_id: Optional[str] = None
    permissions: Set[Permission] = Field(default_factory=set)
    approved_ids: Set[str] = Field(default_factory=set)
    network_enabled: bool = False

    def has(self, permission: Permission) -> bool:
        return permission in self.permissions


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolDefinition(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    description: str
    category: ToolCategory
    permissions: List[Permission]
    risk: RiskLevel
    input_schema: Type[BaseModel]
    timeout_seconds: float = 30.0
    modifies_filesystem: bool = False
    tags: List[str] = Field(default_factory=list)
    handler: Callable[..., Any]

    def public_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category.value,
            "permissions": [p.value for p in self.permissions],
            "risk": self.risk.value,
            "timeout_seconds": self.timeout_seconds,
            "modifies_filesystem": self.modifies_filesystem,
            "tags": self.tags,
            "input_schema": self.input_schema.model_json_schema(),
        }


class Preflight(BaseModel):
    allowed: bool
    requires_approval: bool
    risk: RiskLevel
    reason: str = ""
    requested_permissions: List[Permission] = Field(default_factory=list)
    approval: Optional[ApprovalRequest] = None
    error: Optional[ToolError] = None


# ---------------------------------------------------------------------------
# Agent / orchestration schemas
# ---------------------------------------------------------------------------


class PlannedTask(BaseModel):
    id: str
    title: str
    description: str
    agent: str = "coding"
    dependencies: List[str] = Field(default_factory=list)
    required_tools: List[str] = Field(default_factory=list)
    relevant_context: str = ""
    expected_output: str = ""
    risk: str = "low"
    writes_files: bool = False


class Plan(BaseModel):
    summary: str = ""
    tasks: List[PlannedTask] = Field(default_factory=list)


class ToolInvocation(BaseModel):
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class AgentDecision(BaseModel):
    done: bool = False
    summary: str = ""
    calls: List[ToolInvocation] = Field(default_factory=list)


class TaskStep(BaseModel):
    step: int = 0
    kind: str = "plan"  # plan | thought | tool | error | approval | done
    text: str = ""
    tool_name: Optional[str] = None
    arguments: Optional[Dict[str, Any]] = None
    result: Any = None
    success: Optional[bool] = None


class TaskState(BaseModel):
    id: str
    title: str
    description: str
    agent: str
    dependencies: List[str] = Field(default_factory=list)
    required_tools: List[str] = Field(default_factory=list)
    expected_output: str = ""
    risk: str = "low"
    writes_files: bool = False
    status: str = "pending"  # pending | running | done | failed | blocked
    steps: List[TaskStep] = Field(default_factory=list)
    result: str = ""
    attempts: int = 0
    tool_calls: int = 0


class AgentProfile(BaseModel):
    id: str
    name: str
    description: str
    permissions: Set[Permission]
    tools: List[str]  # "*" or tool names / "category:<category>"
    max_steps: int = 8


class RunEvent(BaseModel):
    seq: int
    type: str
    timestamp: float
    data: Dict[str, Any] = Field(default_factory=dict)


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentRunRequest(BaseModel):
    request: str = Field(min_length=1)
    workspace: str = "."
    model: str = "qwen3:4b"
    agent: Optional[str] = None
    max_tasks: int = 8


class ToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    workspace: str = "."
    agent: str = "coding"
    approval_id: Optional[str] = None


class ApprovalResponse(BaseModel):
    approval_id: str
    decision: str = Field(pattern="^(approve|reject)$")
    reason: Optional[str] = None

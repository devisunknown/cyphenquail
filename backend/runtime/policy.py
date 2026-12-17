"""Permission policy, risk classification, approval requirements and redaction."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from pydantic import BaseModel

from .schemas import (
    RISK_ORDER,
    AgentProfile,
    ApprovalRequest,
    Permission,
    Preflight,
    RiskLevel,
    ToolContext,
    ToolDefinition,
    ToolError,
)
from .workspace import Workspace, WorkspaceError

# ---------------------------------------------------------------------------
# Agent profiles. These are hard caps: an agent can only receive tools it has
# both an explicit allow rule for and the permission for. Agents cannot grant
# themselves more permissions.
# ---------------------------------------------------------------------------

AGENT_PROFILES: Dict[str, AgentProfile] = {
    "orchestrator": AgentProfile(
        id="orchestrator",
        name="Orchestrator",
        description="Delegates work, tracks progress and synthesizes the final answer.",
        permissions={Permission.FILESYSTEM_READ, Permission.GIT_READ, Permission.NETWORK_ACCESS},
        tools=["category:search", "category:web", "git_status", "git_diff", "git_log", "inspect_project"],
        max_steps=4,
    ),
    "planner": AgentProfile(
        id="planner",
        name="Planner",
        description="Breaks requests into ordered, dependency-aware tasks.",
        permissions={Permission.FILESYSTEM_READ, Permission.GIT_READ},
        tools=["category:search", "read_file", "list_directory", "inspect_project", "git_status"],
        max_steps=3,
    ),
    "coding": AgentProfile(
        id="coding",
        name="Coding Agent",
        description="Inspects, edits, runs and tests code in an isolated sandbox.",
        permissions={
            Permission.FILESYSTEM_READ,
            Permission.FILESYSTEM_WRITE,
            Permission.FILESYSTEM_DELETE,
            Permission.TERMINAL_EXECUTE,
            Permission.TERMINAL_INSTALL,
            Permission.GIT_READ,
            Permission.GIT_WRITE,
            Permission.NETWORK_ACCESS,
        },
        tools=[
            "category:filesystem",
            "category:code",
            "category:terminal",
            "category:testing",
            "category:git",
            "category:search",
            "category:projects",
        ],
        max_steps=10,
    ),
    "document": AgentProfile(
        id="document",
        name="Document Agent",
        description="Creates and edits text, Word, PDF, spreadsheet and slide documents.",
        permissions={
            Permission.FILESYSTEM_READ,
            Permission.FILESYSTEM_WRITE,
            Permission.FILESYSTEM_DELETE,
            Permission.DOCUMENT_CREATE,
            Permission.DOCUMENT_MODIFY,
        },
        tools=[
            "category:documents",
            "read_file",
            "read_file_range",
            "get_file_metadata",
            "list_directory",
            "recursive_directory_tree",
            "search_files",
            "find_files_by_name",
            "find_files_by_extension",
        ],
        max_steps=8,
    ),
    "research": AgentProfile(
        id="research",
        name="Research Agent",
        description="Searches the workspace, docs, dependencies and approved web sources.",
        permissions={
            Permission.FILESYSTEM_READ,
            Permission.GIT_READ,
            Permission.NETWORK_ACCESS,
            Permission.EXTERNAL_API_ACCESS,
        },
        tools=[
            "category:search",
            "category:web",
            "read_file",
            "read_file_range",
            "read_multiple_files",
            "get_file_metadata",
            "list_directory",
            "recursive_directory_tree",
            "inspect_project",
            "git_status",
            "git_log",
        ],
        max_steps=6,
    ),
    "testing": AgentProfile(
        id="testing",
        name="Testing Agent",
        description="Runs tests, linters, formatters and type checks, then reports results.",
        permissions={
            Permission.FILESYSTEM_READ,
            Permission.TERMINAL_EXECUTE,
            Permission.TERMINAL_INSTALL,
            Permission.GIT_READ,
            Permission.NETWORK_ACCESS,
        },
        tools=[
            "category:testing",
            "category:filesystem",
            "run_command",
            "run_script",
            "run_python",
            "run_tests",
            "execute_project",
            "inspect_project",
            "detect_project_type",
            "inspect_dependencies",
            "git_status",
            "git_diff",
        ],
        max_steps=8,
    ),
    "reviewer": AgentProfile(
        id="reviewer",
        name="Reviewer Agent",
        description="Reviews changes for bugs, risks and missing tests without editing code.",
        permissions={Permission.FILESYSTEM_READ, Permission.GIT_READ},
        tools=[
            "read_file",
            "read_file_range",
            "read_multiple_files",
            "list_directory",
            "recursive_directory_tree",
            "search_files",
            "find_files_by_name",
            "find_files_by_extension",
            "inspect_project",
            "detect_project_type",
            "detect_languages",
            "inspect_dependencies",
            "inspect_entrypoints",
            "inspect_configuration",
            "search_code_symbols",
            "find_references",
            "analyze_code",
            "detect_code_issues",
            "git_status",
            "git_diff",
            "git_log",
            "git_branch",
            "category:search",
        ],
        max_steps=6,
    ),
}

# ---------------------------------------------------------------------------
# Sensitivity / command heuristics
# ---------------------------------------------------------------------------

SENSITIVE_NAMES = {
    ".env", ".ssh", ".aws", ".gnupg", ".kube", ".docker", ".npmrc", ".pypirc",
    ".netrc", "id_rsa", "id_ed25519", "id_dsa", "credentials", "credentials.json",
    "secrets.json", "secrets.yaml", "secrets.yml", "service-account.json",
    "known_hosts", "authorized_keys", ".git-credentials", "shadow", "passwd",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
SAFE_ENV_EXAMPLES = {".env.example", ".env.sample", ".env.template"}

DESTRUCTIVE_COMMAND_PATTERNS = [
    r"\brm\s+-[a-z]*r[a-z]*f", r"\brm\s+-[a-z]*f[a-z]*r", r"\brm\s+-rf\b",
    r"\bsudo\b", r"\bmkfs\b", r"\bdd\s+if=", r"\bshutdown\b", r"\breboot\b",
    r"\bchmod\s+-R\s+777\b", r"\bchown\s+-R\b", r"\bgit\s+push\s+.*--force",
    r"\bgit\s+reset\s+--hard\b", r"\bgit\s+clean\s+-[a-z]*f", r"\bkill\s+-9\b",
    r":\(\)\s*\{", r"\btruncate\s+-s\s+0\b", r">\s*/dev/sd", r"\bmv\s+.*\s+/",
]
NETWORK_COMMAND_PATTERNS = [
    r"\bcurl\b", r"\bwget\b", r"\bssh\b", r"\bscp\b", r"\brsync\b.*:",
    r"\bgit\s+(clone|fetch|pull|push)\b", r"\bnpm\s+(install|i|update|publish)\b",
    r"\bpnpm\s+(install|add|update)\b", r"\byarn\s+(add|install)\b",
    r"\bpip3?\s+install\b", r"\buv\s+(pip\s+install|sync|add)\b",
    r"\bpoetry\s+(install|add)\b", r"\bpipenv\s+install\b", r"\bapt(-get)?\s+install\b",
    r"\bbrew\s+install\b", r"\bdocker\s+pull\b", r"\bnpx\b",
]
SECRET_ACCESS_PATTERNS = [
    r"/etc/shadow", r"/etc/passwd", r"\.ssh/", r"\.aws/", r"\.env\b",
    r"id_rsa", r"id_ed25519", r"\.npmrc", r"\.netrc", r"credentials",
    r"secrets?\.(json|ya?ml)", r"\.pem\b", r"\.key\b",
]
CODE_DANGER_PATTERNS = [
    r"\bshutil\.rmtree\b", r"\bos\.system\b", r"\bsubprocess\b", r"\bsocket\b",
    r"\brequests\.", r"\burllib\.", r"\bopen\(['\"]/etc/", r"\bctypes\b",
]

# ---------------------------------------------------------------------------
# Redaction / sanitization
# ---------------------------------------------------------------------------

_SECRET_PATTERNS = [
    re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password|passwd|pwd)\s*[:=]\s*['\"]?)[^\s'\",;]{6,}"),
    re.compile(r"\b(?:sk|pk|fc|ghp|gho|ghs|xox[baprs])[-_][A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b"),
]
_ENV_KEY = re.compile(r"(?i)(key|token|secret|password|passwd|credential|auth)")


def redact_text(text: str) -> str:
    if not text:
        return text
    result = text
    for index, pattern in enumerate(_SECRET_PATTERNS):
        if index == 0:
            result = pattern.sub(r"\1[REDACTED]", result)
        elif index == 1:
            result = pattern.sub(r"\1[REDACTED]", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


def sanitize_object(value: Any) -> Any:
    """Recursively redact secrets and drop obvious secret-bearing env names."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [sanitize_object(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_object(item) for item in value]
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _ENV_KEY.search(key_text) and not isinstance(item, (dict, list)):
                cleaned[key_text] = "[REDACTED]"
            elif key_text.lower() in {"env", "environment"} and isinstance(item, dict):
                cleaned[key_text] = sanitize_env(item)
            else:
                cleaned[key_text] = sanitize_object(item)
        return cleaned
    return value


def sanitize_env(env: Dict[str, Any]) -> Dict[str, str]:
    """Keep non-secret environment hints; reject credential-looking names/values."""
    safe: Dict[str, str] = {}
    for key, value in env.items():
        key_text = str(key)
        if _ENV_KEY.search(key_text):
            continue
        text = str(value)
        if redact_text(text) != text:
            continue
        safe[key_text] = text[:4096]
    return safe


def is_sensitive_path(path: str) -> bool:
    normalized = path.replace("\\", "/").lower()
    parts = [part for part in normalized.split("/") if part]
    for part in parts:
        if part in SAFE_ENV_EXAMPLES:
            continue
        if part in SENSITIVE_NAMES or part.startswith(".env.") or part.endswith(tuple(SENSITIVE_SUFFIXES)):
            return True
    if any(part in {".git", ".cyphenquial"} for part in parts) and any(
        part in {"config", "credentials"} for part in parts
    ):
        return True
    return False


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


class PolicyEngine:
    def __init__(self, registry: Any, workspace_roots: Optional[List[Path]] = None):
        self.registry = registry
        self.workspace_roots = [p.resolve() for p in (workspace_roots or [Path.cwd()])]

    # -- profiles / tool scoping ------------------------------------------
    def profile(self, agent_id: str) -> AgentProfile:
        return AGENT_PROFILES.get(agent_id, AGENT_PROFILES["coding"])

    def tool_allowed_for_agent(self, agent_id: str, definition: ToolDefinition) -> bool:
        profile = self.profile(agent_id)
        allowed = False
        for rule in profile.tools:
            if rule == "*":
                allowed = True
            elif rule.startswith("category:") and rule.split(":", 1)[1] == definition.category.value:
                allowed = True
            elif rule == definition.name:
                allowed = True
            elif rule.startswith("!") and rule[1:] == definition.name:
                allowed = False
        if not allowed:
            return False
        required = set(definition.permissions) - {Permission.NETWORK_ACCESS}
        return required.issubset(profile.permissions)

    def visible_tools(self, agent_id: str) -> List[ToolDefinition]:
        return [
            definition
            for definition in self.registry.list()
            if self.tool_allowed_for_agent(agent_id, definition)
        ]

    def context_for(self, agent_id: str, workspace: str, run_id: Optional[str] = None,
                    task_id: Optional[str] = None) -> ToolContext:
        profile = self.profile(agent_id)
        return ToolContext(
            workspace=str(Workspace.open(workspace).root),
            agent=profile.id,
            run_id=run_id,
            task_id=task_id,
            permissions=set(profile.permissions),
        )

    def allowed_workspace(self, workspace: str) -> Workspace:
        path = Path(workspace).expanduser().resolve()
        if not any(path == root or path.is_relative_to(root) for root in self.workspace_roots):
            raise WorkspaceError(
                f"Workspace {path} is outside the configured workspace roots"
            )
        return Workspace.open(path)

    # -- evaluation --------------------------------------------------------
    def evaluate(self, definition: ToolDefinition, args: BaseModel, ctx: ToolContext,
                 call_id: Optional[str] = None) -> Preflight:
        profile = self.profile(ctx.agent)
        errors: List[str] = []
        if not self.tool_allowed_for_agent(ctx.agent, definition):
            return Preflight(
                allowed=False, requires_approval=False, risk=definition.risk,
                reason=f"Tool {definition.name} is not available to the {profile.name}.",
                error=ToolError(code="tool_not_allowed", message=f"Tool {definition.name} is not available to this agent."),
            )

        values = args.model_dump()
        risk = definition.risk
        reasons: List[str] = []
        requested: Set[Permission] = set(definition.permissions)

        # Validate every path argument stays in the workspace and escalate
        # sensitive files. Paths are validated again by tool implementations.
        try:
            ws = Workspace.open(ctx.workspace)
        except WorkspaceError as exc:
            return Preflight(
                allowed=False, requires_approval=False, risk=risk,
                reason=str(exc),
                error=ToolError(code="invalid_workspace", message=str(exc)),
            )
        for key, value in values.items():
            if not isinstance(value, str) or "path" not in key and key not in {"source", "destination", "file"}:
                continue
            if key in {"destination_path", "destination", "source", "path", "file_path", "file", "directory"}:
                try:
                    resolved = ws.resolve(value)
                except WorkspaceError as exc:
                    return Preflight(
                        allowed=False, requires_approval=False, risk=risk,
                        reason=str(exc),
                        error=ToolError(code="path_outside_workspace", message=str(exc)),
                    )
                relative = ws.rel(resolved)
                if is_sensitive_path(relative):
                    risk = RiskLevel.CRITICAL
                    reasons.append(f"sensitive path: {relative}")
                    requested.add(Permission.SECRETS_READ)
                if resolved == ws.root and definition.permissions and Permission.FILESYSTEM_DELETE in definition.permissions:
                    risk = RiskLevel.CRITICAL
                    reasons.append("operation targets the workspace root")

        command_text = "\n".join(
            text for key, text in _pairs(values) if key in {"command", "code", "script", "args"}
        )
        lower = command_text.lower()

        if definition.name in {"run_command", "run_script", "run_python", "run_tests", "execute_project", "run_project"}:
            if any(re.search(pattern, lower) for pattern in DESTRUCTIVE_COMMAND_PATTERNS):
                risk = RiskLevel.HIGH
                reasons.append("destructive or privileged command pattern")
            if any(re.search(pattern, lower) for pattern in NETWORK_COMMAND_PATTERNS):
                risk = RiskLevel.HIGH
                reasons.append("command accesses the network")
                requested.add(Permission.NETWORK_ACCESS)
            if any(re.search(pattern, lower) for pattern in SECRET_ACCESS_PATTERNS):
                risk = RiskLevel.CRITICAL
                reasons.append("command references credential locations")
                requested.add(Permission.SECRETS_READ)
            if any(re.search(pattern, lower) for pattern in CODE_DANGER_PATTERNS):
                risk = RiskLevel.HIGH
                reasons.append("code uses potentially dangerous system/network APIs")
            if values.get("network"):
                risk = RiskLevel.HIGH
                reasons.append("network access requested")
                requested.add(Permission.NETWORK_ACCESS)
            if values.get("privileged") or values.get("sudo"):
                risk = RiskLevel.HIGH
                reasons.append("privileged execution requested")
            # Terminal execution is never silently low risk.
            if RISK_ORDER[risk] < RISK_ORDER[RiskLevel.MEDIUM]:
                risk = RiskLevel.MEDIUM

        if definition.name in {"install_dependencies", "install_project_dependencies"}:
            risk = RiskLevel.HIGH
            reasons.append("dependency installation")
            requested.update({Permission.TERMINAL_INSTALL, Permission.NETWORK_ACCESS})

        if definition.name in {"delete_file"}:
            risk = RiskLevel.HIGH
            reasons.append("deletes a file")
        if definition.name in {"git_restore"}:
            risk = RiskLevel.HIGH
            reasons.append("restores/discards working tree changes")
        if definition.name in {"git_checkout"}:
            risk = RiskLevel.HIGH
            reasons.append("switches branches and can overwrite working tree files")
        if definition.name == "git_commit":
            reasons.append("creates a commit")

        # Secret-bearing arguments get redacted and denied unless explicitly
        # permitted through approval. The policy never auto-grants secrets.
        if any(key.lower() in {"api_key", "token", "password", "secret"} for key in values):
            requested.add(Permission.EXTERNAL_API_ACCESS)

        # Permissions cap check. Missing permissions cannot be fixed by approval.
        missing = requested - set(ctx.permissions)
        if missing:
            missing_names = ", ".join(sorted(p.value for p in missing))
            return Preflight(
                allowed=False,
                requires_approval=False,
                risk=risk,
                reason=f"Missing permission(s): {missing_names}",
                requested_permissions=sorted(requested, key=lambda p: p.value),
                error=ToolError(
                    code="permission_denied",
                    message=f"The {profile.name} is not permitted to use {missing_names}.",
                ),
            )

        requires_approval = RISK_ORDER[risk] >= RISK_ORDER[RiskLevel.HIGH]
        if requires_approval and not reasons:
            reasons.append(f"{risk.value}-risk operation")

        approval = None
        if requires_approval:
            approval_id = call_id or self.make_approval_id(definition.name, values, ctx)
            approval = ApprovalRequest(
                approval_id=approval_id,
                tool_name=definition.name,
                arguments=sanitize_object(values),
                risk=risk,
                permissions=sorted(requested, key=lambda p: p.value),
                reason="; ".join(reasons) or "requires explicit approval",
                summary=self._summary(definition, values),
                workspace=ctx.workspace,
                agent=ctx.agent,
                task_id=ctx.task_id,
            )

        return Preflight(
            allowed=True,
            requires_approval=requires_approval,
            risk=risk,
            reason="; ".join(reasons),
            requested_permissions=sorted(requested, key=lambda p: p.value),
            approval=approval,
        )

    def make_approval_id(self, tool_name: str, args: Dict[str, Any], ctx: ToolContext) -> str:
        raw = json.dumps(
            {"run": ctx.run_id, "task": ctx.task_id, "tool": tool_name, "args": sanitize_object(args)},
            sort_keys=True, default=str,
        )
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"apr_{digest}"

    @staticmethod
    def _summary(definition: ToolDefinition, values: Dict[str, Any]) -> str:
        if definition.name in {"run_command", "run_script", "run_tests", "execute_project"}:
            return f"Run command: {str(values.get('command', ''))[:240]}"
        if definition.name == "run_python":
            return f"Run Python: {str(values.get('code', ''))[:200]}"
        for key in ("path", "file_path", "name", "model"):
            if key in values:
                return f"{definition.name} on {values[key]}"
        return definition.name.replace("_", " ")


def _pairs(mapping: Dict[str, Any]) -> Iterable[Tuple[str, str]]:
    for key, value in mapping.items():
        if key in {"command", "code", "script"}:
            yield key, str(value)
        elif key == "args" and isinstance(value, (list, tuple)):
            yield key, " ".join(str(item) for item in value)
        elif isinstance(value, str):
            yield key, value

"""Sandboxed terminal execution tools.

Every command runs inside a short-lived Docker container with only the
workspace mounted. Host processes are never executed for terminal tools.
"""
from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import Field

from ..registry import get_registry
from ..sandbox import DockerSandbox
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace

registry = get_registry()

TERM_EXEC = [Permission.TERMINAL_EXECUTE]
TERM_INSTALL = [Permission.TERMINAL_EXECUTE, Permission.TERMINAL_INSTALL]

_sandbox: Optional[DockerSandbox] = None


def get_sandbox() -> DockerSandbox:
    global _sandbox
    if _sandbox is None:
        try:
            from ..audit import get_audit

            _sandbox = DockerSandbox(get_audit())
        except Exception:  # pragma: no cover - defensive
            _sandbox = DockerSandbox()
    return _sandbox


class RunCommandArgs(ToolArgs):
    command: str = Field(min_length=1, description="Shell command to run inside the sandbox")
    cwd: str = Field(default=".", description="Workspace-relative working directory")
    timeout_seconds: Optional[float] = Field(default=None, ge=1, le=600)
    network: bool = Field(default=False, description="Allow container network access (requires approval)")
    env: Dict[str, str] = Field(default_factory=dict, description="Non-secret environment overrides")


async def _run(
    ctx: ToolContext,
    command: str,
    cwd: str,
    timeout: Optional[float],
    network: bool,
    env: Dict[str, str],
    image: Optional[str] = None,
    args: Optional[List[str]] = None,
    tool_timeout: float = 120.0,
) -> Dict[str, Any]:
    ws = Workspace.open(ctx.workspace)
    # Validate cwd early (the sandbox repeats the containment check).
    ws.resolve(cwd or ".")
    sandbox = get_sandbox()
    effective_timeout = float(timeout or min(tool_timeout, 120.0))
    result = await sandbox.run(
        workspace=ws.root,
        command=command,
        cwd=cwd or ".",
        timeout=effective_timeout,
        network=network,
        env=env,
        image=image,
        args=args,
    )
    return {
        "success": result.success,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "truncated": result.truncated,
        "command": command,
        "cwd": cwd or ".",
        "image": result.image,
        "duration_ms": result.duration_ms,
        "network": network,
        "error": result.error,
    }


@registry.tool(
    name="run_command",
    description="Run a shell command inside an isolated Docker sandbox with the workspace mounted. Network is off unless requested (requires approval).",
    category=ToolCategory.TERMINAL,
    permissions=TERM_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=RunCommandArgs,
    timeout_seconds=150.0,
    tags=["sandbox", "exec"],
)
async def run_command(ctx: ToolContext, args: RunCommandArgs) -> Dict[str, Any]:
    return await _run(ctx, args.command, args.cwd, args.timeout_seconds, args.network, args.env)


class RunScriptArgs(ToolArgs):
    path: str = Field(description="Workspace-relative script file")
    args: List[str] = Field(default_factory=list, max_length=50)
    cwd: str = "."
    timeout_seconds: Optional[float] = Field(default=None, ge=1, le=600)
    network: bool = False
    env: Dict[str, str] = Field(default_factory=dict)


@registry.tool(
    name="run_script",
    description="Execute a script file from the workspace inside the Docker sandbox, choosing an interpreter by extension.",
    category=ToolCategory.TERMINAL,
    permissions=TERM_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=RunScriptArgs,
    timeout_seconds=150.0,
)
async def run_script(ctx: ToolContext, args: RunScriptArgs) -> Dict[str, Any]:
    ws = Workspace.open(ctx.workspace)
    path = ws.resolve(args.path, must_exist=True)
    if path.is_dir():
        raise ValueError("Expected a script file, got a directory.")
    rel = "/workspace/" + ws.rel(path)
    suffix = path.suffix.lower()
    if suffix == ".py":
        argv = ["python3", rel, *args.args]
    elif suffix in {".js", ".mjs", ".cjs"}:
        argv = ["node", rel, *args.args]
    elif suffix == ".sh":
        argv = ["/bin/sh", rel, *args.args]
    elif suffix == ".ts":
        argv = ["npx", "--yes", "tsx", rel, *args.args]
    else:
        raise ValueError(f"Unsupported script type: {suffix or 'no extension'}")
    command = " ".join(shlex.quote(part) for part in argv)
    return await _run(ctx, command, args.cwd, args.timeout_seconds, args.network, args.env)


class RunPythonArgs(ToolArgs):
    code: str = Field(min_length=1, description="Python source to execute")
    cwd: str = "."
    timeout_seconds: Optional[float] = Field(default=None, ge=1, le=600)
    network: bool = False
    env: Dict[str, str] = Field(default_factory=dict)


@registry.tool(
    name="run_python",
    description="Execute a Python snippet inside a Python 3.12 Docker sandbox with the workspace mounted at /workspace.",
    category=ToolCategory.TERMINAL,
    permissions=TERM_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=RunPythonArgs,
    timeout_seconds=150.0,
)
async def run_python(ctx: ToolContext, args: RunPythonArgs) -> Dict[str, Any]:
    image = os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    return await _run(
        ctx,
        f"python3 -c {shlex.quote(args.code)}",
        args.cwd,
        args.timeout_seconds,
        args.network,
        args.env,
        image=image,
        args=["python3", "-c", args.code],
    )


class RunTestsArgs(ToolArgs):
    command: Optional[str] = Field(default=None, description="Explicit test command, e.g. 'pytest -q'. Auto-detected when omitted.")
    cwd: str = "."
    timeout_seconds: Optional[float] = Field(default=None, ge=1, le=900)
    network: bool = False


def _detect_test_command(ws: Workspace, cwd: str) -> tuple[str, Optional[str]]:
    base = ws.resolve(cwd)
    candidates: List[str] = []
    if (base / "package.json").is_file():
        try:
            import json

            pkg = json.loads((base / "package.json").read_text(encoding="utf-8"))
            if "test" in (pkg.get("scripts") or {}):
                candidates.append("npm test -- --runInBand || npm test")
        except (OSError, ValueError):
            pass
    if (base / "pyproject.toml").is_file() or (base / "pytest.ini").is_file() or (base / "tests").is_dir() or (base / "test").is_dir():
        candidates.append("pytest -q")
    if any(base.glob("test_*.py")) or any(base.glob("*_test.py")):
        candidates.append("pytest -q")
    command = candidates[0] if candidates else "echo 'No test runner detected'"
    if "npm" in command:
        return command, os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
    return command, os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")


@registry.tool(
    name="run_tests",
    description="Run the project's test suite inside the sandbox. Detects pytest or npm test when no command is given.",
    category=ToolCategory.TESTING,
    permissions=TERM_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=RunTestsArgs,
    timeout_seconds=950.0,
)
async def run_tests(ctx: ToolContext, args: RunTestsArgs) -> Dict[str, Any]:
    ws = Workspace.open(ctx.workspace)
    if args.command:
        command, image = args.command, None
    else:
        command, image = _detect_test_command(ws, args.cwd)
    result = await _run(ctx, command, args.cwd, args.timeout_seconds, args.network, {}, image=image, tool_timeout=900.0)
    result["command"] = command
    return result


class InstallDependenciesArgs(ToolArgs):
    manager: str = Field(default="auto", description="pip | npm | pnpm | yarn | auto")
    packages: List[str] = Field(default_factory=list, max_length=40, description="Packages to add; empty installs from the manifest")
    cwd: str = "."
    timeout_seconds: Optional[float] = Field(default=None, ge=5, le=900)


@registry.tool(
    name="install_dependencies",
    description="Install project dependencies inside the sandbox with network access. Python packages are installed into .cyphenquial/deps in the workspace. Requires approval.",
    category=ToolCategory.TERMINAL,
    permissions=TERM_INSTALL,
    risk=RiskLevel.HIGH,
    input_schema=InstallDependenciesArgs,
    timeout_seconds=950.0,
)
async def install_dependencies(ctx: ToolContext, args: InstallDependenciesArgs) -> Dict[str, Any]:
    ws = Workspace.open(ctx.workspace)
    base = ws.resolve(args.cwd)
    manager = args.manager.lower()
    if manager == "auto":
        if (base / "package.json").is_file():
            manager = "npm"
        else:
            manager = "pip"
    for package in args.packages:
        if not package or package.startswith("-") or any(ch in package for ch in " ;|&$`><\n"):
            raise ValueError(f"Unsafe package specifier: {package!r}")
    packages = " ".join(shlex.quote(p) for p in args.packages)
    if manager == "pip":
        command = f"pip install --no-cache-dir --target .cyphenquial/deps {packages or '-r requirements.txt'}"
        image = os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    elif manager in {"npm", "pnpm", "yarn"}:
        if packages:
            verb = "install" if manager == "npm" else "add"
            command = f"{manager} {verb} {packages}"
        else:
            command = f"{manager} install"
        image = os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
    else:
        raise ValueError(f"Unsupported package manager: {manager}")
    env = {"PIP_DISABLE_PIP_VERSION_CHECK": "1", "npm_config_update_notifier": "false"}
    return await _run(ctx, command, args.cwd, args.timeout_seconds, True, env, image=image, tool_timeout=900.0)


class ExecuteProjectArgs(ToolArgs):
    command: Optional[str] = Field(default=None, description="Command to run; detected from project manifests when omitted")
    cwd: str = "."
    timeout_seconds: Optional[float] = Field(default=None, ge=1, le=900)
    network: bool = False


def detect_run_command(ws: Workspace, base: Path) -> tuple[str, Optional[str]]:
    if (base / "package.json").is_file():
        try:
            import json

            pkg = json.loads((base / "package.json").read_text(encoding="utf-8"))
            scripts = pkg.get("scripts") or {}
            for name in ("dev", "start", "serve"):
                if name in scripts:
                    return ("npm run dev" if name == "dev" else f"npm run {name}"), os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
        except (OSError, ValueError):
            pass
    if (base / "manage.py").is_file():
        return "python3 manage.py runserver 0.0.0.0:8000", os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    if (base / "app" / "main.py").is_file() or (base / "main.py").is_file():
        target = "app.main:app" if (base / "app" / "main.py").is_file() else "main:app"
        return f"python3 -m uvicorn {target} --host 0.0.0.0 --port 8000", os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    if (base / "pyproject.toml").is_file() or (base / "requirements.txt").is_file():
        return "python3 main.py", os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    return "echo 'No runnable entrypoint detected'", None


@registry.tool(
    name="execute_project",
    description="Execute the project's start command in the sandbox for a bounded run (foreground, captures output).",
    category=ToolCategory.PROJECTS,
    permissions=TERM_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=ExecuteProjectArgs,
    timeout_seconds=950.0,
)
async def execute_project(ctx: ToolContext, args: ExecuteProjectArgs) -> Dict[str, Any]:
    ws = Workspace.open(ctx.workspace)
    base = ws.resolve(args.cwd)
    if args.command:
        command, image = args.command, None
    else:
        command, image = detect_run_command(ws, base)
    result = await _run(ctx, command, args.cwd, args.timeout_seconds, args.network, {}, image=image, tool_timeout=900.0)
    result["command"] = command
    return result

"""Git integration tools.

Read tools are low risk. Write tools run on the host repository without
network access; destructive operations require approval, secrets are never
committed, and restore operations create a workspace backup first.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import Field

from ..policy import is_sensitive_path
from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace
from .filesystem import _guard_sensitive, _ws

registry = get_registry()

GIT_R = [Permission.GIT_READ]
GIT_W = [Permission.GIT_READ, Permission.GIT_WRITE]

BRANCH_RE = re.compile(r"^(?!-)[A-Za-z0-9._/-]{1,120}$")
SECRET_VALUE_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:sk|pk|ghp|gho|ghs|ghu|xox[baprs])[-_][A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"(?i)(?:api[_-]?key|secret|token|password|passwd|pwd)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
]
SECRET_SCAN_SKIP_SUFFIXES = {".lock", ".min.js", ".map", ".snap"}


async def _git(ws: Workspace, *args: str, timeout: float = 20.0, max_chars: int = 20000) -> Dict[str, Any]:
    executable = shutil.which("git")
    if not executable:
        return {"available": False, "success": False, "exit_code": None, "stdout": "", "stderr": "git is not installed.", "error": "git is not installed."}
    env = {"PATH": os.getenv("PATH", ""), "HOME": os.getenv("HOME", ""), "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    try:
        proc = await asyncio.create_subprocess_exec(
            executable, *args,
            cwd=str(ws.root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except Exception:
            pass
        return {"available": True, "success": False, "exit_code": None, "stdout": "", "stderr": f"git {' '.join(args)} timed out.", "error": "git command timed out"}
    except OSError as exc:
        return {"available": False, "success": False, "exit_code": None, "stdout": "", "stderr": str(exc), "error": str(exc)}
    stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")
    truncated = len(stdout) > max_chars
    return {
        "available": True,
        "success": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": stdout[:max_chars],
        "stderr": stderr[:4000],
        "truncated": truncated,
        **({"error": stderr.strip() or f"git exited with code {proc.returncode}"} if proc.returncode != 0 else {}),
    }


async def _is_repo(ws: Workspace) -> bool:
    result = await _git(ws, "rev-parse", "--is-inside-work-tree", timeout=10, max_chars=100)
    return bool(result.get("success")) and result.get("stdout", "").strip() == "true"


async def _require_repo(ws: Workspace) -> None:
    if not await _is_repo(ws):
        raise ValueError("The workspace is not a Git repository. Run 'git init' first.")


async def _dirty_paths(ws: Workspace) -> List[str]:
    result = await _git(ws, "status", "--porcelain=v1", timeout=10)
    paths: List[str] = []
    for line in result.get("stdout", "").splitlines():
        if len(line) > 3:
            paths.append(line[3:].split(" -> ")[-1])
    return paths


def _resolve_repo_path(ws: Workspace, rel: str, must_exist: bool = False) -> tuple[Path, str]:
    path = ws.resolve(rel, must_exist=must_exist)
    if path == ws.root:
        raise ValueError("Refusing to operate on the repository root path directly.")
    rel_path = ws.rel(path)
    if is_sensitive_path(rel_path):
        raise ValueError(f"Refusing to operate on sensitive path: {rel_path}")
    return path, rel_path


def _resolve_filter_path(ws: Workspace, rel: str) -> str:
    path = ws.resolve(rel, must_exist=True)
    rel_path = ws.rel(path)
    if rel_path != "." and is_sensitive_path(rel_path):
        raise ValueError(f"Refusing to operate on sensitive path: {rel_path}")
    return rel_path


def _backup_any(ws: Workspace, path: Path) -> Optional[str]:
    if not path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    base = ws.root / ".cyphenquial" / "backups" / stamp
    destination = base / path.relative_to(ws.root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir():
        shutil.copytree(path, destination)
    else:
        shutil.copy2(path, destination)
    return ws.rel(destination)


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------


class GitCommandArgs(ToolArgs):
    path: str = "."


@registry.tool(
    name="git_status",
    description="Show structured Git repository status: branch, upstream tracking, staged/unstaged/untracked files.",
    category=ToolCategory.GIT,
    permissions=GIT_R,
    risk=RiskLevel.LOW,
    input_schema=GitCommandArgs,
)
async def git_status(ctx: ToolContext, args: GitCommandArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    ws.resolve(args.path, must_exist=True)
    if not await _is_repo(ws):
        return {"success": False, "is_git_repo": False, "error": "Not a Git repository."}
    result = await _git(ws, "status", "--porcelain=v1", "--branch")
    if not result.get("success"):
        return {"success": False, "error": result.get("error"), "stderr": result.get("stderr")}
    branch = ""
    upstream = ""
    ahead = behind = 0
    files: List[Dict[str, str]] = []
    for line in result["stdout"].splitlines():
        if line.startswith("## "):
            header = line[3:]
            if "..." in header:
                branch_part, rest = header.split("...", 1)
                branch = branch_part.strip()
                upstream = rest.split(" ", 1)[0].strip()
                ahead_match = re.search(r"ahead (\d+)", rest)
                behind_match = re.search(r"behind (\d+)", rest)
                ahead = int(ahead_match.group(1)) if ahead_match else 0
                behind = int(behind_match.group(1)) if behind_match else 0
            else:
                branch = header.split(" ", 1)[0].strip()
        elif len(line) >= 3:
            index_status, work_status = line[0], line[1]
            path = line[3:].split(" -> ")[-1]
            state = "untracked" if index_status == "?" else ("staged" if index_status not in " " else "modified")
            files.append({"path": path, "index": index_status, "worktree": work_status, "state": state})
    staged = [entry["path"] for entry in files if entry["index"] not in " ?"]
    unstaged = [entry["path"] for entry in files if entry["worktree"] != " "]
    untracked = [entry["path"] for entry in files if entry["state"] == "untracked"]
    return {
        "success": True,
        "is_git_repo": True,
        "branch": branch,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "clean": not files,
        "files": files,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
    }


class GitDiffArgs(ToolArgs):
    staged: bool = Field(default=False, description="Show staged changes (git diff --cached)")
    path: Optional[str] = Field(default=None, description="Optional workspace-relative file or directory filter")
    context_lines: int = Field(default=3, ge=0, le=20)
    max_chars: int = Field(default=20000, ge=200, le=100000)


@registry.tool(
    name="git_diff",
    description="Show unified Git diff for unstaged or staged changes, optionally scoped to a path.",
    category=ToolCategory.GIT,
    permissions=GIT_R,
    risk=RiskLevel.LOW,
    input_schema=GitDiffArgs,
)
async def git_diff(ctx: ToolContext, args: GitDiffArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    await _require_repo(ws)
    command = ["diff", f"-U{args.context_lines}"]
    if args.staged:
        command.append("--cached")
    rel: Optional[str] = None
    if args.path:
        rel = _resolve_filter_path(ws, args.path)
        command += ["--", rel]
    result = await _git(ws, *command, max_chars=args.max_chars)
    if not result.get("success"):
        return {"success": False, "error": result.get("error")}
    stat = await _git(ws, "diff", "--stat", *(["--cached"] if args.staged else []), *(["--", rel] if rel else []), max_chars=4000)
    return {
        "success": True,
        "staged": args.staged,
        "diff": result["stdout"],
        "stat": stat.get("stdout", "").strip(),
        "truncated": result.get("truncated", False),
    }


class GitLogArgs(ToolArgs):
    limit: int = Field(default=10, ge=1, le=100)
    path: Optional[str] = None


@registry.tool(
    name="git_log",
    description="List recent commits with hash, author, relative date and subject.",
    category=ToolCategory.GIT,
    permissions=GIT_R,
    risk=RiskLevel.LOW,
    input_schema=GitLogArgs,
)
async def git_log(ctx: ToolContext, args: GitLogArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    await _require_repo(ws)
    command = ["log", f"-{args.limit}", "--pretty=format:%H%x1f%h%x1f%an%x1f%ar%x1f%s"]
    if args.path:
        rel = _resolve_filter_path(ws, args.path)
        command += ["--", rel]
    result = await _git(ws, *command)
    if not result.get("success"):
        if "does not have any commits" in result.get("stderr", "") or result.get("exit_code") == 128:
            return {"success": True, "commits": [], "count": 0}
        return {"success": False, "error": result.get("error")}
    commits = []
    for line in result["stdout"].splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            commits.append({"hash": parts[0], "short_hash": parts[1], "author": parts[2], "date": parts[3], "subject": parts[4]})
    return {"success": True, "commits": commits, "count": len(commits)}


@registry.tool(
    name="git_branch",
    description="List local Git branches and show the current branch.",
    category=ToolCategory.GIT,
    permissions=GIT_R,
    risk=RiskLevel.LOW,
    input_schema=GitCommandArgs,
)
async def git_branch(ctx: ToolContext, args: GitCommandArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    await _require_repo(ws)
    result = await _git(ws, "branch", "--format=%(HEAD)%09%(refname:short)%09%(upstream:short)")
    if not result.get("success"):
        return {"success": False, "error": result.get("error")}
    branches = []
    current = ""
    for line in result["stdout"].splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        entry = {"name": parts[1], "current": parts[0] == "*", "upstream": parts[2] if len(parts) > 2 else ""}
        if entry["current"]:
            current = entry["name"]
        branches.append(entry)
    return {"success": True, "current": current, "branches": branches, "count": len(branches)}


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------


class GitCreateBranchArgs(ToolArgs):
    name: str
    checkout: bool = True


@registry.tool(
    name="git_create_branch",
    description="Create a new Git branch (and optionally switch to it).",
    category=ToolCategory.GIT,
    permissions=GIT_W,
    risk=RiskLevel.MEDIUM,
    input_schema=GitCreateBranchArgs,
)
async def git_create_branch(ctx: ToolContext, args: GitCreateBranchArgs) -> Dict[str, Any]:
    if not BRANCH_RE.match(args.name) or ".." in args.name or args.name.endswith(("/", ".lock")):
        raise ValueError("Invalid branch name.")
    ws = _ws(ctx)
    await _require_repo(ws)
    existing = await _git(ws, "branch", "--list", args.name, max_chars=1000)
    if existing.get("success") and existing["stdout"].strip():
        raise ValueError(f"Branch {args.name!r} already exists.")
    command = ["switch", "-c", args.name] if args.checkout else ["branch", args.name]
    result = await _git(ws, *command)
    if not result.get("success"):
        return {"success": False, "error": result.get("error"), "stderr": result.get("stderr")}
    return {"success": True, "branch": args.name, "checked_out": args.checkout, "output": result["stdout"].strip() or result["stderr"].strip()}


class GitCheckoutArgs(ToolArgs):
    branch: str
    allow_dirty: bool = Field(default=False, description="Allow switching with uncommitted changes (may conflict)")


@registry.tool(
    name="git_checkout",
    description="Switch to an existing Git branch. Refuses when the working tree is dirty unless allow_dirty=true. Requires approval.",
    category=ToolCategory.GIT,
    permissions=GIT_W,
    risk=RiskLevel.HIGH,
    input_schema=GitCheckoutArgs,
)
async def git_checkout(ctx: ToolContext, args: GitCheckoutArgs) -> Dict[str, Any]:
    if not BRANCH_RE.match(args.branch):
        raise ValueError("Invalid branch name.")
    ws = _ws(ctx)
    await _require_repo(ws)
    if not args.allow_dirty:
        dirty = await _dirty_paths(ws)
        if dirty:
            raise ValueError(f"Working tree has uncommitted changes ({len(dirty)} path(s)); commit/stash them or pass allow_dirty=true.")
    result = await _git(ws, "switch", args.branch)
    if not result.get("success"):
        return {"success": False, "error": result.get("error"), "stderr": result.get("stderr")}
    return {"success": True, "branch": args.branch, "output": result["stdout"].strip() or result["stderr"].strip()}


class GitStageArgs(ToolArgs):
    paths: List[str] = Field(min_length=1, max_length=200)


async def _stage(ws: Workspace, paths: List[str]) -> List[str]:
    resolved: List[str] = []
    for rel in paths:
        _, rel_path = _resolve_repo_path(ws, rel, must_exist=True)
        resolved.append(rel_path)
    result = await _git(ws, "add", "--", *resolved)
    if not result.get("success"):
        raise ValueError(result.get("error") or "git add failed")
    return resolved


@registry.tool(
    name="git_stage",
    description="Stage specific workspace files for commit, rejecting sensitive paths such as .env or private keys.",
    category=ToolCategory.GIT,
    permissions=GIT_W,
    risk=RiskLevel.MEDIUM,
    input_schema=GitStageArgs,
)
async def git_stage(ctx: ToolContext, args: GitStageArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    await _require_repo(ws)
    staged = await _stage(ws, args.paths)
    return {"success": True, "staged": staged, "count": len(staged)}


def _scan_staged_secrets(diff_text: str) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    current_file = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        if any(current_file.endswith(suffix) for suffix in SECRET_SCAN_SKIP_SUFFIXES):
            continue
        added = line[1:]
        for pattern in SECRET_VALUE_PATTERNS:
            if pattern.search(added):
                findings.append({"path": current_file, "pattern": pattern.pattern[:40]})
                break
    return findings


async def _ensure_identity(ws: Workspace) -> List[str]:
    prefix: List[str] = []
    for key, fallback in (("user.name", "Cyphenquial Agent"), ("user.email", "agent@cyphenquial.local")):
        result = await _git(ws, "config", "--get", key, timeout=5, max_chars=200)
        if not result.get("stdout", "").strip():
            prefix += ["-c", f"{key}={fallback}"]
    return prefix


class GitCommitArgs(ToolArgs):
    message: str = Field(min_length=1, max_length=5000)
    files: Optional[List[str]] = Field(default=None, description="Optional files to stage before committing")
    add_all: bool = Field(default=False, description="Stage all tracked and untracked changes before committing")


@registry.tool(
    name="git_commit",
    description="Create a Git commit from staged changes (optionally staging files first). Blocks secrets and sensitive files.",
    category=ToolCategory.GIT,
    permissions=GIT_W,
    risk=RiskLevel.MEDIUM,
    input_schema=GitCommitArgs,
)
async def git_commit(ctx: ToolContext, args: GitCommitArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    await _require_repo(ws)
    if args.add_all and args.files:
        raise ValueError("Use either add_all or files, not both.")
    if args.files:
        await _stage(ws, args.files)
    elif args.add_all:
        result = await _git(ws, "add", "-A")
        if not result.get("success"):
            raise ValueError(result.get("error") or "git add -A failed")
    staged = await _git(ws, "diff", "--cached", "--name-only", max_chars=20000)
    staged_files = [line for line in staged.get("stdout", "").splitlines() if line.strip()]
    if not staged_files:
        raise ValueError("Nothing is staged to commit.")
    blocked = [name for name in staged_files if is_sensitive_path(name)]
    if blocked:
        raise ValueError(f"Refusing to commit sensitive file(s): {', '.join(blocked)}. Unstage them first.")
    diff = await _git(ws, "diff", "--cached", "--unified=0", max_chars=400000)
    findings = _scan_staged_secrets(diff.get("stdout", ""))
    if findings:
        locations = ", ".join(sorted({finding["path"] or "unknown" for finding in findings})[:10])
        raise ValueError(f"Refusing to commit: possible secret detected in staged changes ({locations}). Remove the secret and rotate it if it was ever real.")
    identity = await _ensure_identity(ws)
    result = await _git(ws, *identity, "commit", "-m", args.message, timeout=60)
    if not result.get("success"):
        return {"success": False, "error": result.get("error"), "stderr": result.get("stderr")}
    head = await _git(ws, "rev-parse", "--short", "HEAD", max_chars=100)
    stat = await _git(ws, "show", "--stat", "--oneline", "HEAD", max_chars=4000)
    return {
        "success": True,
        "commit": head.get("stdout", "").strip(),
        "files": staged_files,
        "output": result["stdout"].strip(),
        "stat": stat.get("stdout", "").strip(),
    }


class GitRestoreArgs(ToolArgs):
    paths: List[str] = Field(min_length=1, max_length=200)
    staged: bool = Field(default=False, description="Restore the index instead of the working tree")
    source: str = Field(default="HEAD", description="Commit or tree to restore from")


@registry.tool(
    name="git_restore",
    description="Restore files from a Git revision. Backs up working-tree files first and refuses sensitive paths. Requires approval.",
    category=ToolCategory.GIT,
    permissions=GIT_W,
    risk=RiskLevel.HIGH,
    input_schema=GitRestoreArgs,
)
async def git_restore(ctx: ToolContext, args: GitRestoreArgs) -> Dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9._/~^-]{1,200}", args.source) or args.source.startswith("-"):
        raise ValueError("Invalid source revision.")
    ws = _ws(ctx)
    await _require_repo(ws)
    resolved: List[tuple[Path, str]] = []
    backups: Dict[str, str] = {}
    for rel in args.paths:
        path, rel_path = _resolve_repo_path(ws, rel, must_exist=False)
        resolved.append((path, rel_path))
        if not args.staged:
            backup = _backup_any(ws, path)
            if backup:
                backups[rel_path] = backup
    command = ["restore"]
    if args.staged:
        command.append("--staged")
    else:
        command += ["--source", args.source, "--worktree"]
    command += ["--", *[rel for _, rel in resolved]]
    result = await _git(ws, *command)
    if not result.get("success"):
        return {"success": False, "error": result.get("error"), "stderr": result.get("stderr"), "backups": backups}
    return {"success": True, "restored": [rel for _, rel in resolved], "staged": args.staged, "source": args.source, "backups": backups}

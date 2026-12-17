"""Search tools scoped to the workspace and project history."""
from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from pydantic import Field

from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace, is_binary, read_text
from .code import LANG_BY_EXT
from .filesystem import _ws
from .git import _git, _is_repo

registry = get_registry()

SEARCH_R = [Permission.FILESYSTEM_READ]
SEARCH_GIT = [Permission.FILESYSTEM_READ, Permission.GIT_READ]

CODE_LANGUAGES: Dict[str, set[str]] = {
    "python": {".py", ".pyi"},
    "typescript": {".ts", ".tsx"},
    "javascript": {".js", ".jsx", ".mjs", ".cjs"},
    "rust": {".rs"},
    "go": {".go"},
    "java": {".java"},
    "kotlin": {".kt", ".kts"},
    "ruby": {".rb"},
    "php": {".php"},
    "c": {".c", ".h"},
    "cpp": {".cpp", ".cc", ".cxx", ".hpp", ".hh", ".h"},
    "csharp": {".cs"},
    "swift": {".swift"},
    "sql": {".sql"},
    "shell": {".sh", ".bash", ".zsh"},
    "css": {".css", ".scss", ".sass", ".less"},
    "html": {".html", ".htm"},
}
DOC_EXTS = {".md", ".markdown", ".rst", ".txt", ".adoc"}
MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024


def _compile(query: str, regex: bool, case_sensitive: bool) -> re.Pattern[str]:
    try:
        return re.compile(query if regex else re.escape(query), 0 if case_sensitive else re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"Invalid regex: {exc}") from exc


def _matches_filters(path: Path, rel: str, include: Optional[Iterable[str]], exclude: Optional[Iterable[str]]) -> bool:
    if include and not any(fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(rel, pattern) for pattern in include):
        return False
    if exclude and any(fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(rel, pattern) for pattern in exclude):
        return False
    return True


def _search_lines(
    ws: Workspace,
    base: Path,
    pattern: re.Pattern[str],
    *,
    include: Optional[Iterable[str]] = None,
    exclude: Optional[Iterable[str]] = None,
    context_lines: int = 0,
    max_results: int = 100,
    extensions: Optional[set[str]] = None,
    use_gitignore: bool = True,
) -> tuple[List[Dict[str, Any]], bool]:
    results: List[Dict[str, Any]] = []
    truncated = False
    for path in ws.walk(ws.rel(base), max_files=5000):
        rel = ws.rel(path)
        if extensions is not None and path.suffix.lower() not in extensions:
            continue
        if not _matches_filters(path, rel, include, exclude):
            continue
        try:
            if path.stat().st_size > MAX_SEARCH_FILE_BYTES or is_binary(path):
                continue
            text = read_text(path)
        except OSError:
            continue
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if pattern.search(line):
                entry: Dict[str, Any] = {"path": rel, "line": index + 1, "snippet": line.strip()[:300]}
                if context_lines:
                    start = max(0, index - context_lines)
                    end = min(len(lines), index + context_lines + 1)
                    entry["context"] = [f"{start + 1 + offset}: {lines[start + offset][:300]}" for offset in range(end - start)]
                results.append(entry)
                if len(results) >= max_results:
                    truncated = True
                    return results, truncated
    del use_gitignore
    return results, truncated


class SearchWorkspaceArgs(ToolArgs):
    query: str = Field(min_length=1)
    path: str = "."
    regex: bool = False
    case_sensitive: bool = False
    include: List[str] = Field(default_factory=list, description="Glob patterns to include, e.g. ['*.ts', '*.tsx']")
    exclude: List[str] = Field(default_factory=list, description="Glob patterns to exclude")
    context_lines: int = Field(default=0, ge=0, le=3)
    max_results: int = Field(default=100, ge=1, le=500)


@registry.tool(
    name="search_workspace",
    description="Search all text files in the workspace for literal text or a regex, with optional glob filters and context lines.",
    category=ToolCategory.SEARCH,
    permissions=SEARCH_R,
    risk=RiskLevel.LOW,
    input_schema=SearchWorkspaceArgs,
)
async def search_workspace(ctx: ToolContext, args: SearchWorkspaceArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    pattern = _compile(args.query, args.regex, args.case_sensitive)
    results, truncated = _search_lines(
        ws, base, pattern,
        include=args.include or None, exclude=args.exclude or None,
        context_lines=args.context_lines, max_results=args.max_results,
    )
    return {"success": True, "query": args.query, "results": results, "count": len(results), "truncated": truncated}


class SearchCodeArgs(ToolArgs):
    query: str = Field(min_length=1)
    path: str = "."
    language: Optional[str] = Field(default=None, description="Language filter, e.g. python, typescript, rust")
    regex: bool = False
    case_sensitive: bool = False
    include: List[str] = Field(default_factory=list)
    exclude: List[str] = Field(default_factory=list)
    max_results: int = Field(default=100, ge=1, le=500)


@registry.tool(
    name="search_code",
    description="Search source code files, optionally filtered by language or glob patterns.",
    category=ToolCategory.SEARCH,
    permissions=SEARCH_R,
    risk=RiskLevel.LOW,
    input_schema=SearchCodeArgs,
)
async def search_code(ctx: ToolContext, args: SearchCodeArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    extensions: Optional[set[str]] = None
    if args.language:
        language = args.language.lower()
        if language not in CODE_LANGUAGES:
            raise ValueError(f"Unsupported language {args.language!r}. Supported: {', '.join(sorted(CODE_LANGUAGES))}")
        extensions = CODE_LANGUAGES[language]
    else:
        extensions = {ext for exts in CODE_LANGUAGES.values() for ext in exts} | set(LANG_BY_EXT)
    pattern = _compile(args.query, args.regex, args.case_sensitive)
    results, truncated = _search_lines(
        ws, base, pattern,
        include=args.include or None, exclude=args.exclude or None,
        max_results=args.max_results, extensions=extensions,
    )
    for entry in results:
        entry["language"] = LANG_BY_EXT.get(Path(entry["path"]).suffix.lower(), "code")
    return {"success": True, "query": args.query, "language": args.language, "results": results, "count": len(results), "truncated": truncated}


class SearchDocumentationArgs(ToolArgs):
    query: str = Field(min_length=1)
    path: str = "."
    include: List[str] = Field(default_factory=list)
    context_lines: int = Field(default=1, ge=0, le=3)
    max_results: int = Field(default=50, ge=1, le=300)


@registry.tool(
    name="search_documentation",
    description="Search Markdown, reStructuredText, plain-text docs and READMEs in the workspace.",
    category=ToolCategory.SEARCH,
    permissions=SEARCH_R,
    risk=RiskLevel.LOW,
    input_schema=SearchDocumentationArgs,
)
async def search_documentation(ctx: ToolContext, args: SearchDocumentationArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    pattern = _compile(args.query, False, False)
    results, truncated = _search_lines(
        ws, base, pattern,
        include=args.include or None, context_lines=args.context_lines,
        max_results=args.max_results, extensions=DOC_EXTS,
    )
    # Add the nearest preceding Markdown heading to each hit for context.
    heading_cache: Dict[str, List[str]] = {}
    for entry in results:
        rel = entry["path"]
        if rel not in heading_cache:
            try:
                heading_cache[rel] = read_text(ws.resolve(rel)).splitlines()
            except OSError:
                heading_cache[rel] = []
        lines = heading_cache[rel]
        heading = ""
        for idx in range(min(entry["line"] - 1, len(lines)) - 1, -1, -1):
            if lines[idx].lstrip().startswith("#"):
                heading = lines[idx].lstrip("# ").strip()
                break
        entry["section"] = heading
    return {"success": True, "query": args.query, "results": results, "count": len(results), "truncated": truncated}


class SearchDependenciesArgs(ToolArgs):
    name: str = Field(min_length=1)
    path: str = "."
    ecosystem: Optional[str] = Field(default=None, description="npm | pip | cargo | go")


@registry.tool(
    name="search_dependencies",
    description="Find where a dependency is declared or imported across package.json, requirements, pyproject, Cargo.toml and go.mod files.",
    category=ToolCategory.SEARCH,
    permissions=SEARCH_R,
    risk=RiskLevel.LOW,
    input_schema=SearchDependenciesArgs,
)
async def search_dependencies(ctx: ToolContext, args: SearchDependenciesArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    needle = args.name.lower()
    ecosystem = args.ecosystem.lower() if args.ecosystem else None
    matches: List[Dict[str, Any]] = []
    for path in ws.walk(ws.rel(base), max_files=4000):
        rel = ws.rel(path)
        filename = path.name.lower()
        try:
            text = read_text(path)
        except OSError:
            continue
        if filename == "package.json" and ecosystem in {None, "npm", "node"}:
            try:
                pkg = json.loads(text)
            except ValueError:
                continue
            for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                for dep, version in (pkg.get(section) or {}).items():
                    if needle in dep.lower():
                        matches.append({"ecosystem": "npm", "manifest": rel, "name": dep, "version": str(version), "section": section})
        elif filename in {"requirements.txt", "requirements-dev.txt", "requirements-dev.in"} or filename.startswith("requirements") and filename.endswith(".txt"):
            if ecosystem in {None, "pip", "python"}:
                for number, line in enumerate(text.splitlines(), start=1):
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#") and needle in stripped.lower():
                        matches.append({"ecosystem": "pip", "manifest": rel, "line": number, "spec": stripped[:200]})
        elif filename == "pyproject.toml" and ecosystem in {None, "pip", "python"}:
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower() and not line.lstrip().startswith("#"):
                    matches.append({"ecosystem": "pip", "manifest": rel, "line": number, "spec": line.strip()[:200]})
        elif filename == "cargo.toml" and ecosystem in {None, "cargo", "rust"}:
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower() and "=" in line:
                    matches.append({"ecosystem": "cargo", "manifest": rel, "line": number, "spec": line.strip()[:200]})
        elif filename == "go.mod" and ecosystem in {None, "go"}:
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower() and ("require" in line or line.strip().startswith(tuple("abcdefghijklmnopqrstuvwxyz"))):
                    if "/" in line or "require" in line:
                        matches.append({"ecosystem": "go", "manifest": rel, "line": number, "spec": line.strip()[:200]})
        elif filename in {"pipfile"} and ecosystem in {None, "pip", "python"}:
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower() and "=" in line:
                    matches.append({"ecosystem": "pip", "manifest": rel, "line": number, "spec": line.strip()[:200]})
    return {"success": True, "name": args.name, "matches": matches, "count": len(matches)}


class SearchHistoryArgs(ToolArgs):
    query: str = Field(min_length=1)
    path: str = "."
    limit: int = Field(default=20, ge=1, le=100)


@registry.tool(
    name="search_project_history",
    description="Search Git commit history for commits whose diff adds/removes the query (pickaxe search).",
    category=ToolCategory.SEARCH,
    permissions=SEARCH_GIT,
    risk=RiskLevel.LOW,
    input_schema=SearchHistoryArgs,
)
async def search_project_history(ctx: ToolContext, args: SearchHistoryArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    ws.resolve(args.path, must_exist=True)
    if not await _is_repo(ws):
        return {"success": True, "is_git_repo": False, "commits": [], "message": "Not a Git repository."}
    result = await _git(
        ws, "log", f"-{args.limit}", "--pretty=format:%H%x1f%h%x1f%an%x1f%ar%x1f%s", "-S", args.query, "--", args.path,
        timeout=30, max_chars=20000,
    )
    if not result.get("success"):
        if result.get("exit_code") == 128:
            return {"success": True, "is_git_repo": True, "commits": [], "count": 0}
        return {"success": False, "error": result.get("error"), "commits": [], "count": 0}
    commits = []
    for line in result["stdout"].splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            commits.append({"hash": parts[0], "short_hash": parts[1], "author": parts[2], "date": parts[3], "subject": parts[4]})
    return {"success": True, "is_git_repo": True, "query": args.query, "commits": commits, "count": len(commits)}

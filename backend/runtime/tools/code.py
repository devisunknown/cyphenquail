"""Codebase inspection, Python-aware editing and code-quality tools."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import textwrap
import tokenize
import io
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import Field

from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace, WorkspaceError, is_binary, read_text
from .filesystem import _exact_edit, _guard_sensitive, _ws, apply_unified_diff

registry = get_registry()
CODE_R = [Permission.FILESYSTEM_READ]
CODE_W = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE]
CODE_RUN = [Permission.FILESYSTEM_READ, Permission.TERMINAL_EXECUTE]

FRAMEWORK_HINTS = {
    "fastapi": "FastAPI", "django": "Django", "flask": "Flask", "react": "React",
    "next": "Next.js", "vue": "Vue", "svelte": "Svelte", "express": "Express",
    "nestjs": "NestJS", "@nestjs/core": "NestJS", "langgraph": "LangGraph",
    "langchain": "LangChain", "tauri": "Tauri", "vite": "Vite", "electron": "Electron",
}

LANG_BY_EXT = {
    ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript",
    ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".rs": "Rust",
    ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".rb": "Ruby", ".php": "PHP",
    ".cs": "C#", ".swift": "Swift", ".c": "C", ".h": "C/C++", ".cpp": "C++",
    ".cc": "C++", ".css": "CSS", ".scss": "SCSS", ".html": "HTML", ".sql": "SQL",
    ".sh": "Shell", ".json": "JSON", ".yaml": "YAML", ".yml": "YAML", ".md": "Markdown",
    ".toml": "TOML",
}

CONFIG_NAMES = {
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "tsconfig.json",
    "vite.config.ts", "vite.config.js", "next.config.js", "next.config.mjs", "pyproject.toml",
    "requirements.txt", "setup.py", "setup.cfg", "Pipfile", "poetry.lock", "uv.lock",
    "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "Makefile", "Dockerfile",
    "docker-compose.yml", "docker-compose.yaml", ".env.example", "tauri.conf.json",
    "tailwind.config.js", "tailwind.config.ts", "eslint.config.js", ".eslintrc.json",
    "ruff.toml", ".ruff.toml", "mypy.ini", "pytest.ini", "tox.ini", "jest.config.js",
}

DEPENDENCY_FILES = {
    "package.json", "requirements.txt", "pyproject.toml", "Pipfile", "poetry.lock",
    "uv.lock", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "Gemfile",
    "composer.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
}


def _git_read(ws: Workspace, *args: str, timeout: float = 15.0) -> Dict[str, Any]:
    executable = shutil.which("git")
    if not executable:
        return {"available": False, "error": "git is not installed.", "output": ""}
    try:
        proc = subprocess.run(
            [executable, *args], cwd=str(ws.root),
            capture_output=True, text=True, timeout=timeout,
            env={"PATH": os.getenv("PATH", ""), "HOME": os.getenv("HOME", ""), "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "error": str(exc), "output": ""}
    return {
        "available": True,
        "exit_code": proc.returncode,
        "output": proc.stdout[:20000],
        "stderr": proc.stderr[:4000],
        "success": proc.returncode == 0,
    }


def _is_git_repo(ws: Workspace) -> bool:
    result = _git_read(ws, "rev-parse", "--is-inside-work-tree")
    return bool(result.get("success")) and result.get("output", "").strip() == "true"


def _project_info(ws: Workspace, base: Path) -> Dict[str, Any]:
    files = list(ws.walk(ws.rel(base), max_files=8000))
    names = {path.name for path in files}
    rels = [ws.rel(path) for path in files]
    languages: Dict[str, int] = {}
    for path in files:
        language = LANG_BY_EXT.get(path.suffix.lower())
        if language:
            languages[language] = languages.get(language, 0) + 1

    frameworks: List[str] = []
    package_manager = "unknown"
    if "package.json" in names:
        package_manager = "npm"
        if "pnpm-lock.yaml" in names:
            package_manager = "pnpm"
        elif "yarn.lock" in names:
            package_manager = "yarn"
        elif "bun.lockb" in names or "bun.lock" in names:
            package_manager = "bun"
        package_paths = [p for p in files if p.name == "package.json"]
        for package_path in package_paths[:20]:
            try:
                pkg = json.loads(package_path.read_text(encoding="utf-8"))
                deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
                for key, label in FRAMEWORK_HINTS.items():
                    if key in deps and label not in frameworks:
                        frameworks.append(label)
            except (OSError, ValueError):
                pass
    if any(name in names for name in {"pyproject.toml", "requirements.txt", "setup.py", "Pipfile"}):
        if "poetry.lock" in names:
            package_manager = "poetry"
        elif "uv.lock" in names:
            package_manager = "uv"
        elif "Pipfile" in names:
            package_manager = "pipenv"
        else:
            package_manager = "pip" if package_manager == "unknown" else package_manager
        for pyfile in [p for p in files if p.suffix == ".py"][:200]:
            try:
                text = read_text(pyfile)
                lowered = text.lower()
                for key, label in (("fastapi", "FastAPI"), ("django", "Django"), ("flask", "Flask"), ("langgraph", "LangGraph"), ("langchain", "LangChain")):
                    if re.search(rf"\b{key}\b", lowered) and label not in frameworks:
                        frameworks.append(label)
            except OSError:
                pass
    if "Cargo.toml" in names:
        package_manager = "cargo"
    if "go.mod" in names:
        package_manager = "go modules"
    if "tauri.conf.json" in [Path(rel).name for rel in rels] and "Tauri" not in frameworks:
        frameworks.append("Tauri")

    entrypoints: List[str] = []
    for rel in rels:
        name = Path(rel).name
        if name in {"main.py", "app.py", "server.py", "manage.py", "index.ts", "index.tsx", "main.ts", "main.tsx", "main.rs", "lib.rs", "main.go"} or rel.startswith("src-tauri/src/"):
            if rel not in entrypoints:
                entrypoints.append(rel)
    if "package.json" in names:
        for package_path in [p for p in files if p.name == "package.json"][:5]:
            try:
                pkg = json.loads(package_path.read_text(encoding="utf-8"))
                if isinstance(pkg.get("main"), str):
                    entrypoints.append(str((package_path.parent / pkg["main"]).relative_to(ws.root)).replace(os.sep, "/"))
                for script in (pkg.get("scripts") or {}):
                    entrypoints.append(f"package.json script: {script}")
            except (OSError, ValueError):
                pass

    test_dirs = sorted({rel.split("/")[0] + "/" for rel in rels if rel.split("/")[0].lower() in {"tests", "test", "__tests__", "spec"}} | {str(Path(rel).parent) + "/" for rel in rels if "/" in rel and Path(rel).name.startswith("test_")})
    project_type = "Python" if "Python" in languages else (languages and max(languages, key=languages.get) or "Unknown")
    if frameworks:
        project_type = frameworks[0]
    elif "package.json" in names and "TypeScript" in languages:
        project_type = "Node.js / TypeScript"
    elif "package.json" in names:
        project_type = "Node.js"
    return {
        "path": ws.rel(base),
        "project_type": project_type,
        "languages": dict(sorted(languages.items(), key=lambda item: -item[1])),
        "frameworks": frameworks,
        "package_manager": package_manager,
        "entrypoints": entrypoints[:50],
        "dependency_files": sorted(path for path in rels if Path(path).name in DEPENDENCY_FILES),
        "config_files": sorted(path for path in rels if Path(path).name in CONFIG_NAMES),
        "test_directories": test_dirs,
        "file_count": len(files),
        "top_level": sorted({rel.split("/")[0] for rel in rels})[:80],
        "is_git_repo": _is_git_repo(ws),
    }


def _simple_path_args(prefix: str, description: str) -> type[ToolArgs]:
    class _Args(ToolArgs):
        path: str = Field(default=".", description="Workspace-relative directory or file")
    _Args.__name__ = prefix
    _Args.__doc__ = description
    return _Args


InspectProjectArgs = _simple_path_args("InspectProjectArgs", "Inspect project args")
DetectProjectTypeArgs = _simple_path_args("DetectProjectTypeArgs", "Project type args")
DetectLanguagesArgs = _simple_path_args("DetectLanguagesArgs", "Language args")
InspectDependenciesArgs = _simple_path_args("InspectDependenciesArgs", "Dependency args")
InspectEntrypointsArgs = _simple_path_args("InspectEntrypointsArgs", "Entrypoint args")
InspectConfigurationArgs = _simple_path_args("InspectConfigurationArgs", "Config args")
InspectGitStatusArgs = _simple_path_args("InspectGitStatusArgs", "Git status args")


def _base_dir(ctx: ToolContext, rel: str) -> Tuple[Workspace, Path]:
    ws = _ws(ctx)
    base = ws.resolve(rel, must_exist=True)
    _guard_sensitive(ctx, ws, base)
    return ws, base


@registry.tool(
    name="inspect_project",
    description="Inspect a project: framework, languages, package manager, entrypoints, dependency/config files, tests and structure.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=InspectProjectArgs,
)
async def inspect_project(ctx: ToolContext, args: InspectProjectArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    return {"success": True, **_project_info(ws, base)}


@registry.tool(
    name="detect_project_type",
    description="Detect the primary project type/framework in a workspace directory.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=DetectProjectTypeArgs,
)
async def detect_project_type(ctx: ToolContext, args: DetectProjectTypeArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    info = _project_info(ws, base)
    return {"success": True, "path": info["path"], "project_type": info["project_type"], "frameworks": info["frameworks"], "package_manager": info["package_manager"]}


@registry.tool(
    name="detect_languages",
    description="Detect languages used in a workspace directory with file counts.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=DetectLanguagesArgs,
)
async def detect_languages(ctx: ToolContext, args: DetectLanguagesArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    info = _project_info(ws, base)
    return {"success": True, "path": info["path"], "languages": info["languages"]}


@registry.tool(
    name="inspect_dependencies",
    description="Inspect dependency manifests for Python, Node.js, Rust and Go projects.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=InspectDependenciesArgs,
)
async def inspect_dependencies(ctx: ToolContext, args: InspectDependenciesArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    manifests: Dict[str, Any] = {}
    for path in ws.walk(ws.rel(base), max_files=3000):
        name = path.name
        if name == "package.json":
            try:
                pkg = json.loads(read_text(path))
                manifests[ws.rel(path)] = {"dependencies": pkg.get("dependencies", {}), "dev_dependencies": pkg.get("devDependencies", {}), "scripts": pkg.get("scripts", {})}
            except ValueError as exc:
                manifests[ws.rel(path)] = {"error": str(exc)}
        elif name == "requirements.txt":
            lines = [line.strip() for line in read_text(path).splitlines() if line.strip() and not line.strip().startswith("#")]
            manifests[ws.rel(path)] = {"requirements": lines[:300]}
        elif name == "pyproject.toml":
            try:
                data = tomllib.loads(read_text(path))
                project = data.get("project", {})
                poetry = data.get("tool", {}).get("poetry", {})
                manifests[ws.rel(path)] = {"dependencies": project.get("dependencies", poetry.get("dependencies", {})), "optional": project.get("optional-dependencies", {}), "build_backend": data.get("build-system", {}).get("build-backend")}
            except (ValueError, tomllib.TOMLDecodeError) as exc:
                manifests[ws.rel(path)] = {"error": str(exc)}
        elif name == "go.mod":
            manifests[ws.rel(path)] = {"lines": read_text(path).splitlines()[:200]}
        elif name == "Cargo.toml":
            try:
                manifests[ws.rel(path)] = tomllib.loads(read_text(path))
            except (ValueError, tomllib.TOMLDecodeError) as exc:
                manifests[ws.rel(path)] = {"error": str(exc)}
    return {"success": True, "path": ws.rel(base), "manifests": manifests}


@registry.tool(
    name="inspect_entrypoints",
    description="Find likely application entrypoints and package scripts.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=InspectEntrypointsArgs,
)
async def inspect_entrypoints(ctx: ToolContext, args: InspectEntrypointsArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    info = _project_info(ws, base)
    return {"success": True, "path": info["path"], "entrypoints": info["entrypoints"]}


@registry.tool(
    name="inspect_configuration",
    description="List project configuration files and their metadata.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=InspectConfigurationArgs,
)
async def inspect_configuration(ctx: ToolContext, args: InspectConfigurationArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    configs = []
    for path in ws.walk(ws.rel(base), max_files=5000):
        if path.name in CONFIG_NAMES:
            configs.append(ws.metadata(path))
    return {"success": True, "path": ws.rel(base), "config_files": configs, "count": len(configs)}


@registry.tool(
    name="inspect_git_status",
    description="Read Git repository status, branch and recent commits without modifying anything.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=InspectGitStatusArgs,
)
async def inspect_git_status(ctx: ToolContext, args: InspectGitStatusArgs) -> Dict[str, Any]:
    ws, _ = _base_dir(ctx, args.path)
    if not _is_git_repo(ws):
        return {"success": True, "is_git_repo": False, "message": "Not a Git repository."}
    status = _git_read(ws, "status", "--short", "--branch")
    branch = _git_read(ws, "branch", "--show-current")
    log = _git_read(ws, "log", "-5", "--pretty=format:%h %s")
    return {"success": bool(status.get("success")), "is_git_repo": True, "branch": branch.get("output", "").strip(), "status": status.get("output", ""), "recent_commits": log.get("output", "").splitlines()}


class SearchSymbolsArgs(ToolArgs):
    query: str = Field(min_length=1, description="Symbol name or regex fragment")
    path: str = "."
    regex: bool = False
    max_results: int = Field(default=100, ge=1, le=500)


@registry.tool(
    name="search_code_symbols",
    description="Search for function, class, method, interface and variable definitions by name.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=SearchSymbolsArgs,
)
async def search_code_symbols(ctx: ToolContext, args: SearchSymbolsArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    try:
        pattern = re.compile(args.query if args.regex else re.escape(args.query), re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"Invalid regex: {exc}") from exc
    symbol_re = re.compile(r"^\s*(?:async\s+)?(?:def|class|function|interface|type|enum|struct|fn|const|let|var|export\s+(?:default\s+)?(?:function|class|const|interface|type))\s+([A-Za-z_$][\w$]*)")
    results = []
    for path in ws.walk(ws.rel(base), max_files=6000):
        if path.suffix.lower() not in {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".kt", ".rb", ".php", ".cs", ".c", ".cpp", ".h"}:
            continue
        for number, line in enumerate(read_text(path).splitlines(), start=1):
            match = symbol_re.search(line)
            if match and pattern.search(match.group(1)):
                kind = "class" if re.search(r"\b(class|interface|struct|enum|type)\b", line) else "function"
                results.append({"path": ws.rel(path), "line": number, "symbol": match.group(1), "kind": kind, "signature": line.strip()[:240]})
                if len(results) >= args.max_results:
                    return {"success": True, "query": args.query, "results": results, "count": len(results), "truncated": True}
    return {"success": True, "query": args.query, "results": results, "count": len(results), "truncated": False}


class FindReferencesArgs(ToolArgs):
    symbol: str = Field(min_length=1)
    path: str = "."
    max_results: int = Field(default=200, ge=1, le=1000)


@registry.tool(
    name="find_references",
    description="Find references to an identifier across workspace source and config files.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=FindReferencesArgs,
)
async def find_references(ctx: ToolContext, args: FindReferencesArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    pattern = re.compile(rf"(?<![\w$]){re.escape(args.symbol)}(?![\w$])")
    results = []
    for path in ws.walk(ws.rel(base), max_files=6000):
        if is_binary(path) or path.suffix.lower() in {".lock", ".map"}:
            continue
        for number, line in enumerate(read_text(path).splitlines(), start=1):
            if pattern.search(line):
                results.append({"path": ws.rel(path), "line": number, "snippet": line.strip()[:240]})
                if len(results) >= args.max_results:
                    return {"success": True, "symbol": args.symbol, "results": results, "count": len(results), "truncated": True}
    return {"success": True, "symbol": args.symbol, "results": results, "count": len(results), "truncated": False}


# ---------------------------------------------------------------------------
# Code modification
# ---------------------------------------------------------------------------


def _read_source(ctx: ToolContext, rel: str) -> Tuple[Workspace, Path, str]:
    ws = _ws(ctx)
    path = ws.resolve(rel, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.is_dir() or is_binary(path):
        raise ValueError("Expected a text source file.")
    return ws, path, read_text(path)


def _validate_python(path: Path, content: str) -> None:
    if path.suffix == ".py":
        try:
            ast.parse(content, filename=str(path))
        except SyntaxError as exc:
            raise ValueError(f"Refusing to write invalid Python: {exc.msg} at line {exc.lineno}") from exc


class EditCodeArgs(ToolArgs):
    path: str
    old_text: str = Field(min_length=1)
    new_text: str = ""
    replace_all: bool = False
    expected_replacements: Optional[int] = Field(default=None, ge=1)


@registry.tool(
    name="edit_code",
    description="Exact-match code edit with Python syntax validation, ambiguity detection, backup and atomic write.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=EditCodeArgs,
    modifies_filesystem=True,
)
async def edit_code(ctx: ToolContext, args: EditCodeArgs) -> Dict[str, Any]:
    ws, path, text = _read_source(ctx, args.path)
    updated, replacements = _exact_edit(text, args.old_text, args.new_text, args.replace_all, args.expected_replacements)
    _validate_python(path, updated)
    if updated == text:
        return {"success": True, "path": ws.rel(path), "replacements": 0, "changed": False}
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "replacements": replacements, "changed": True, "backup": backup, "summary": f"{replacements} replacement(s) in {ws.rel(path)}"}


class CreateModuleArgs(ToolArgs):
    path: str
    content: str
    overwrite: bool = False


@registry.tool(
    name="create_module",
    description="Create a new source module after validating Python syntax; refuses overwrite unless requested.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateModuleArgs,
    modifies_filesystem=True,
)
async def create_module(ctx: ToolContext, args: CreateModuleArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path)
    _guard_sensitive(ctx, ws, path)
    if path.exists() and not args.overwrite:
        raise ValueError(f"{ws.rel(path)} already exists; pass overwrite=true to replace it.")
    _validate_python(Path(args.path), args.content)
    backup = ws.backup(path) if path.exists() else None
    ws.atomic_write(path, args.content)
    return {"success": True, "path": ws.rel(path), "created": True, "backup": backup, "metadata": ws.metadata(path)}


def _replace_ast_node(ctx: ToolContext, path_rel: str, node_name: str, new_definition: str, node_type: type[ast.AST]) -> Dict[str, Any]:
    ws, path, text = _read_source(ctx, path_rel)
    if path.suffix != ".py":
        raise ValueError("AST modification is currently supported for Python files; use edit_code/apply_code_patch for other languages.")
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise ValueError(f"Existing file has a syntax error: {exc}") from exc
    matches = [node for node in ast.walk(tree) if isinstance(node, node_type) and getattr(node, "name", None) == node_name]
    if not matches:
        raise ValueError(f"No {node_type.__name__} named {node_name} found.")
    if len(matches) > 1:
        raise ValueError(f"Ambiguous: {len(matches)} definitions named {node_name}.")
    node = matches[0]
    start = min([node.lineno] + [dec.lineno for dec in getattr(node, "decorator_list", [])])
    end = node.end_lineno or node.lineno
    lines = text.splitlines(keepends=True)
    replacement = textwrap.dedent(new_definition).rstrip() + "\n"
    if node.col_offset > 0:
        replacement = textwrap.indent(replacement, " " * node.col_offset)
    updated = "".join(lines[: start - 1]) + replacement + "".join(lines[end:])
    _validate_python(path, updated)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "symbol": node_name, "replaced_lines": [start, end], "backup": backup}


class ModifyFunctionArgs(ToolArgs):
    path: str
    name: str
    new_definition: str = Field(description="Complete replacement Python function definition, including def and body")


@registry.tool(
    name="modify_function",
    description="Replace a Python function by name using AST span detection, then validate syntax.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=ModifyFunctionArgs,
    modifies_filesystem=True,
)
async def modify_function(ctx: ToolContext, args: ModifyFunctionArgs) -> Dict[str, Any]:
    return _replace_ast_node(ctx, args.path, args.name, args.new_definition, (ast.FunctionDef, ast.AsyncFunctionDef))  # type: ignore[arg-type]


class ModifyClassArgs(ToolArgs):
    path: str
    name: str
    new_definition: str = Field(description="Complete replacement Python class definition")


@registry.tool(
    name="modify_class",
    description="Replace a Python class by name using AST span detection, then validate syntax.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=ModifyClassArgs,
    modifies_filesystem=True,
)
async def modify_class(ctx: ToolContext, args: ModifyClassArgs) -> Dict[str, Any]:
    return _replace_ast_node(ctx, args.path, args.name, args.new_definition, ast.ClassDef)


class AddImportArgs(ToolArgs):
    path: str
    module: str = Field(description="Module path, e.g. pathlib or collections")
    name: Optional[str] = Field(default=None, description="Import a name from module: from <module> import <name>")
    alias: Optional[str] = None


@registry.tool(
    name="add_import",
    description="Add a Python import if it is not already present, placing it after docstring/future imports.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=AddImportArgs,
    modifies_filesystem=True,
)
async def add_import(ctx: ToolContext, args: AddImportArgs) -> Dict[str, Any]:
    ws, path, text = _read_source(ctx, args.path)
    if path.suffix != ".py":
        raise ValueError("add_import currently supports Python files; use edit_code for other languages.")
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise ValueError(f"Existing file has a syntax error: {exc}") from exc
    statement = f"import {args.module}" if not args.name else f"from {args.module} import {args.name}"
    if args.alias:
        statement += f" as {args.alias}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == args.module and (args.alias or None) == alias.asname and not args.name:
                    return {"success": True, "path": ws.rel(path), "added": False, "statement": statement, "reason": "already imported"}
        if isinstance(node, ast.ImportFrom) and node.module == args.module and args.name:
            for alias in node.names:
                if alias.name == args.name and (args.alias or None) == alias.asname:
                    return {"success": True, "path": ws.rel(path), "added": False, "statement": statement, "reason": "already imported"}
    lines = text.splitlines(keepends=True)
    insert_at = 0
    for index, node in enumerate(tree.body):
        if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            insert_at = node.end_lineno or node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module == "__future__":
            insert_at = node.end_lineno or node.lineno
        else:
            break
    if insert_at == 0 and tree.body and not isinstance(tree.body[0], (ast.Import, ast.ImportFrom)):
        # Keep shebang/encoding comments at the top.
        for line in lines:
            if line.startswith("#!") or re.match(r"#.*coding[:=]", line):
                insert_at += 1
            else:
                break
    block = statement + "\n"
    if insert_at > 0 and insert_at <= len(lines) and not lines[insert_at - 1].endswith("\n"):
        lines[insert_at - 1] += "\n"
    lines.insert(insert_at, block)
    updated = "".join(lines)
    _validate_python(path, updated)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "added": True, "statement": statement, "line": insert_at + 1, "backup": backup}


class RemoveImportArgs(ToolArgs):
    path: str
    module: str
    name: Optional[str] = None


@registry.tool(
    name="remove_import",
    description="Remove a Python import (or one imported name) if present, then validate syntax.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=RemoveImportArgs,
    modifies_filesystem=True,
)
async def remove_import(ctx: ToolContext, args: RemoveImportArgs) -> Dict[str, Any]:
    ws, path, text = _read_source(ctx, args.path)
    if path.suffix != ".py":
        raise ValueError("remove_import currently supports Python files.")
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise ValueError(f"Existing file has a syntax error: {exc}") from exc
    targets = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == args.module and args.name:
            remaining = [alias for alias in node.names if alias.name != args.name]
            if len(remaining) != len(node.names):
                targets.append((node, remaining))
        elif isinstance(node, ast.Import):
            remaining = [alias for alias in node.names if alias.name != args.module]
            if len(remaining) != len(node.names):
                targets.append((node, remaining))
    if not targets:
        return {"success": True, "path": ws.rel(path), "removed": False, "reason": "import not found"}
    lines = text.splitlines(keepends=True)
    for node, remaining in sorted(targets, key=lambda pair: pair[0].lineno, reverse=True):
        start = node.lineno - 1
        end = node.end_lineno or node.lineno
        if remaining:
            if isinstance(node, ast.ImportFrom):
                names = ", ".join(alias.name + (f" as {alias.asname}" if alias.asname else "") for alias in remaining)
                lines[start:end] = [f"from {node.module} import {names}\n"]
            else:
                names = ", ".join(alias.name + (f" as {alias.asname}" if alias.asname else "") for alias in remaining)
                lines[start:end] = [f"import {names}\n"]
        else:
            lines[start:end] = []
    updated = "".join(lines)
    _validate_python(path, updated)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "removed": True, "backup": backup}


class ApplyCodePatchArgs(ToolArgs):
    path: str
    diff: str = Field(min_length=1)


@registry.tool(
    name="apply_code_patch",
    description="Apply a unified diff to a source file, validate Python syntax and create a backup.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=ApplyCodePatchArgs,
    modifies_filesystem=True,
)
async def apply_code_patch(ctx: ToolContext, args: ApplyCodePatchArgs) -> Dict[str, Any]:
    ws, path, original = _read_source(ctx, args.path)
    updated, added, removed = apply_unified_diff(original, args.diff)
    _validate_python(path, updated)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "lines_added": added, "lines_removed": removed, "backup": backup}


class RefactorCodeArgs(ToolArgs):
    path: str
    old_name: str = Field(min_length=1)
    new_name: str = Field(min_length=1, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")


@registry.tool(
    name="refactor_code",
    description="Rename a Python identifier safely (tokens only, skipping comments/strings), validate syntax and back up.",
    category=ToolCategory.CODE,
    permissions=CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=RefactorCodeArgs,
    modifies_filesystem=True,
)
async def refactor_code(ctx: ToolContext, args: RefactorCodeArgs) -> Dict[str, Any]:
    ws, path, text = _read_source(ctx, args.path)
    if path.suffix != ".py":
        raise ValueError("refactor_code currently supports Python files; use edit_code for other languages.")
    if not re.search(rf"\b{re.escape(args.old_name)}\b", text):
        raise ValueError(f"Identifier {args.old_name} not found.")
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except tokenize.TokenError as exc:
        raise ValueError(f"Could not tokenize file: {exc}") from exc
    changed = 0
    updated_tokens = []
    for token in tokens:
        if token.type == tokenize.NAME and token.string == args.old_name:
            changed += 1
            token = tokenize.TokenInfo(token.type, args.new_name, token.start, token.end, token.line)
        updated_tokens.append(token)
    updated = tokenize.untokenize(updated_tokens)
    _validate_python(path, updated)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "renamed": changed, "old_name": args.old_name, "new_name": args.new_name, "backup": backup}


# ---------------------------------------------------------------------------
# Code quality (only invokes tools that are actually installed on the host)
# ---------------------------------------------------------------------------


def _run_quality_tool(name: str, command: List[str], cwd: Path, timeout: float = 45.0) -> Dict[str, Any]:
    executable = shutil.which(command[0])
    if not executable:
        return {"available": False, "tool": name, "message": f"{command[0]} is not installed; skipped."}
    try:
        proc = subprocess.run(
            [executable, *command[1:]], cwd=str(cwd), capture_output=True, text=True,
            timeout=timeout, env={"PATH": os.getenv("PATH", ""), "HOME": os.getenv("HOME", ""), "PYTHONIOENCODING": "utf-8"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": True, "tool": name, "success": False, "error": str(exc)}
    return {
        "available": True, "tool": name, "success": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": proc.stdout[:20000],
        "stderr": proc.stderr[:8000],
    }


class LintArgs(ToolArgs):
    path: str = "."
    fix: bool = False
    extra_args: List[str] = Field(default_factory=list, max_length=10)


@registry.tool(
    name="lint_code",
    description="Lint Python with Ruff if Ruff is installed; returns structured findings, never installs tools.",
    category=ToolCategory.TESTING,
    permissions=CODE_RUN,
    risk=RiskLevel.MEDIUM,
    input_schema=LintArgs,
)
async def lint_code(ctx: ToolContext, args: LintArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    command = ["ruff", "check", ws.rel(base), "--output-format", "json"]
    if args.fix:
        command.append("--fix")
    # Reject arbitrary flags; only safe, known options are accepted.
    allowed = {"--select", "--ignore", "--extend-select", "--line-length"}
    extras = []
    index = 0
    while index < len(args.extra_args):
        flag = args.extra_args[index]
        if flag not in allowed or index + 1 >= len(args.extra_args):
            raise ValueError(f"Unsupported or incomplete extra arg: {flag}")
        extras.extend([flag, args.extra_args[index + 1]])
        index += 2
    command.extend(extras)
    return {"success": True, **(_run_quality_tool("ruff", command, ws.root))}


class FormatArgs(ToolArgs):
    path: str = "."
    check: bool = False


@registry.tool(
    name="format_code",
    description="Format Python with Black if installed. Set check=true to report without modifying files.",
    category=ToolCategory.TESTING,
    permissions=CODE_W if not False else CODE_W,
    risk=RiskLevel.MEDIUM,
    input_schema=FormatArgs,
    modifies_filesystem=True,
)
async def format_code(ctx: ToolContext, args: FormatArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    command = ["black", ws.rel(base)]
    if args.check:
        command.append("--check")
    return {"success": True, **(_run_quality_tool("black", command, ws.root))}


class TypeCheckArgs(ToolArgs):
    path: str = "."


@registry.tool(
    name="type_check",
    description="Type-check Python with mypy if installed.",
    category=ToolCategory.TESTING,
    permissions=CODE_RUN,
    risk=RiskLevel.MEDIUM,
    input_schema=TypeCheckArgs,
)
async def type_check(ctx: ToolContext, args: TypeCheckArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    return {"success": True, **(_run_quality_tool("mypy", ["mypy", ws.rel(base), "--ignore-missing-imports"], ws.root))}


class AnalyzeCodeArgs(ToolArgs):
    path: str = "."
    max_files: int = Field(default=200, ge=1, le=1000)


@registry.tool(
    name="analyze_code",
    description="Analyze Python files for AST structure, function/class counts and complexity hotspots.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=AnalyzeCodeArgs,
)
async def analyze_code(ctx: ToolContext, args: AnalyzeCodeArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    results = []
    total_functions = total_classes = 0
    for path in ws.walk(ws.rel(base), max_files=args.max_files):
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(read_text(path))
        except SyntaxError as exc:
            results.append({"path": ws.rel(path), "error": f"SyntaxError line {exc.lineno}: {exc.msg}"})
            continue
        functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
        total_functions += len(functions)
        total_classes += len(classes)
        hotspots = sorted(
            [
                {"name": node.name, "line": node.lineno, "complexity": 1 + sum(isinstance(child, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.BoolOp, ast.IfExp, ast.comprehension)) for child in ast.walk(node))}
                for node in functions
            ],
            key=lambda item: -item["complexity"],
        )[:5]
        results.append({"path": ws.rel(path), "lines": len(read_text(path).splitlines()), "functions": len(functions), "classes": len(classes), "hotspots": hotspots})
    return {"success": True, "path": ws.rel(base), "files": results, "total_functions": total_functions, "total_classes": total_classes}


class DetectIssuesArgs(ToolArgs):
    path: str = "."
    max_results: int = Field(default=200, ge=1, le=1000)


@registry.tool(
    name="detect_code_issues",
    description="Scan source files for common issues: TODO/FIXME, bare except, eval/exec, debug prints, hardcoded secrets.",
    category=ToolCategory.CODE,
    permissions=CODE_R,
    risk=RiskLevel.LOW,
    input_schema=DetectIssuesArgs,
)
async def detect_code_issues(ctx: ToolContext, args: DetectIssuesArgs) -> Dict[str, Any]:
    ws, base = _base_dir(ctx, args.path)
    patterns = [
        ("todo", re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")),
        ("bare_except", re.compile(r"^\s*except\s*:")),
        ("eval_exec", re.compile(r"\b(eval|exec)\s*\(")),
        ("debug_print", re.compile(r"^\s*print\s*\(")),
        ("hardcoded_secret", re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
        ("debugger", re.compile(r"\b(breakpoint\(\)|debugger\b|pdb\.set_trace)")),
    ]
    issues = []
    for path in ws.walk(ws.rel(base), max_files=4000):
        if path.suffix.lower() not in {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java"}:
            continue
        for number, line in enumerate(read_text(path).splitlines(), start=1):
            for kind, regex in patterns:
                if regex.search(line):
                    issues.append({"path": ws.rel(path), "line": number, "kind": kind, "snippet": line.strip()[:200]})
                    if len(issues) >= args.max_results:
                        return {"success": True, "issues": issues, "count": len(issues), "truncated": True}
    return {"success": True, "issues": issues, "count": len(issues), "truncated": False}

"""Project management tools: templates, scaffolding, dependencies and services."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import Field

from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace
from .code import _project_info
from .filesystem import _guard_sensitive, _ws
from .terminal import _run, detect_run_command, get_sandbox

registry = get_registry()

PROJ_R = [Permission.FILESYSTEM_READ]
PROJ_W = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE]
PROJ_EXEC = [Permission.FILESYSTEM_READ, Permission.TERMINAL_EXECUTE]
PROJ_INSTALL = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE, Permission.TERMINAL_EXECUTE, Permission.TERMINAL_INSTALL]

TEMPLATES: Dict[str, Dict[str, str]] = {
    "fastapi": {
        "app/__init__.py": "",
        "app/main.py": (
            "from fastapi import FastAPI\n\n"
            "app = FastAPI(title=\"{{name}}\", description=\"{{description}}\")\n\n\n"
            "@app.get(\"/health\")\n"
            "async def health():\n"
            "    return {\"status\": \"ok\"}\n\n\n"
            "@app.get(\"/\")\n"
            "async def root():\n"
            "    return {\"message\": \"Hello from {{name}}\"}\n"
        ),
        "requirements.txt": "fastapi>=0.115\nuvicorn[standard]>=0.30\npytest>=8\nhttpx>=0.27\n",
        "tests/test_health.py": (
            "from fastapi.testclient import TestClient\n"
            "from app.main import app\n\n"
            "client = TestClient(app)\n\n\n"
            "def test_health():\n"
            "    response = client.get(\"/health\")\n"
            "    assert response.status_code == 200\n"
            "    assert response.json() == {\"status\": \"ok\"}\n"
        ),
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\npip install -r requirements.txt\nuvicorn app.main:app --reload\n```\n",
        ".gitignore": ".venv/\n__pycache__/\n*.pyc\n.pytest_cache/\n.env\n",
    },
    "flask": {
        "app.py": (
            "from flask import Flask, jsonify\n\n"
            "app = Flask(__name__)\n\n\n"
            "@app.get(\"/health\")\n"
            "def health():\n"
            "    return jsonify(status=\"ok\")\n\n\n"
            "@app.get(\"/\")\n"
            "def index():\n"
            "    return jsonify(message=\"Hello from {{name}}\")\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    app.run(debug=True)\n"
        ),
        "requirements.txt": "flask>=3\npytest>=8\n",
        "tests/test_app.py": (
            "from app import app\n\n\n"
            "def test_health():\n"
            "    client = app.test_client()\n"
            "    assert client.get(\"/health\").status_code == 200\n"
        ),
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\npip install -r requirements.txt\nflask --app app run\n```\n",
        ".gitignore": ".venv/\n__pycache__/\n*.pyc\n.pytest_cache/\n.env\n",
    },
    "django": {
        "manage.py": (
            "#!/usr/bin/env python\nimport os\nimport sys\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    os.environ.setdefault(\"DJANGO_SETTINGS_MODULE\", \"{{package}}.settings\")\n"
            "    from django.core.management import execute_from_command_line\n"
            "    execute_from_command_line(sys.argv)\n"
        ),
        "{{package}}/__init__.py": "",
        "{{package}}/settings.py": (
            "from pathlib import Path\n\n"
            "BASE_DIR = Path(__file__).resolve().parent.parent\n"
            "SECRET_KEY = \"dev-only-change-me\"\n"
            "DEBUG = True\n"
            "ALLOWED_HOSTS = [\"*\"]\n"
            "INSTALLED_APPS = [\n"
            "    \"django.contrib.contenttypes\",\n"
            "    \"django.contrib.staticfiles\",\n"
            "]\n"
            "MIDDLEWARE = [\n"
            "    \"django.middleware.common.CommonMiddleware\",\n"
            "]\n"
            "ROOT_URLCONF = \"{{package}}.urls\"\n"
            "TEMPLATES = []\n"
            "DATABASES = {\"default\": {\"ENGINE\": \"django.db.backends.sqlite3\", \"NAME\": BASE_DIR / \"db.sqlite3\"}}\n"
            "STATIC_URL = \"static/\"\n"
            "DEFAULT_AUTO_FIELD = \"django.db.models.BigAutoField\"\n"
        ),
        "{{package}}/urls.py": (
            "from django.http import JsonResponse\n"
            "from django.urls import path\n\n\n"
            "def health(request):\n"
            "    return JsonResponse({\"status\": \"ok\"})\n\n\n"
            "urlpatterns = [path(\"health/\", health)]\n"
        ),
        "{{package}}/wsgi.py": (
            "import os\nfrom django.core.wsgi import get_wsgi_application\n\n"
            "os.environ.setdefault(\"DJANGO_SETTINGS_MODULE\", \"{{package}}.settings\")\n"
            "application = get_wsgi_application()\n"
        ),
        "requirements.txt": "django>=5\n",
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\npip install -r requirements.txt\npython manage.py runserver\n```\n",
        ".gitignore": ".venv/\n__pycache__/\n*.pyc\ndb.sqlite3\n.env\n",
    },
    "react": {
        "package.json": (
            "{\n  \"name\": \"{{package-dash}}\",\n  \"private\": true,\n  \"version\": \"0.1.0\",\n  \"type\": \"module\",\n"
            "  \"scripts\": {\"dev\": \"vite\", \"build\": \"vite build\", \"preview\": \"vite preview\"},\n"
            "  \"dependencies\": {\"react\": \"^18.3.1\", \"react-dom\": \"^18.3.1\"},\n"
            "  \"devDependencies\": {\"@vitejs/plugin-react\": \"^4.3.4\", \"vite\": \"^5.4.11\"}\n}\n"
        ),
        "index.html": "<!doctype html>\n<html lang=\"en\">\n  <head>\n    <meta charset=\"UTF-8\" />\n    <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />\n    <title>{{name}}</title>\n  </head>\n  <body>\n    <div id=\"root\"></div>\n    <script type=\"module\" src=\"/src/main.tsx\"></script>\n  </body>\n</html>\n",
        "vite.config.ts": "import { defineConfig } from \"vite\";\nimport react from \"@vitejs/plugin-react\";\n\nexport default defineConfig({ plugins: [react()] });\n",
        "src/main.tsx": "import React from \"react\";\nimport ReactDOM from \"react-dom/client\";\nimport App from \"./App\";\nimport \"./index.css\";\n\nReactDOM.createRoot(document.getElementById(\"root\")!).render(\n  <React.StrictMode>\n    <App />\n  </React.StrictMode>,\n);\n",
        "src/App.tsx": "export default function App() {\n  return (\n    <main style={{ fontFamily: \"system-ui\", padding: 32 }}>\n      <h1>{{name}}</h1>\n      <p>{{description}}</p>\n    </main>\n  );\n}\n",
        "src/index.css": "body { margin: 0; background: #fafaf9; color: #1c1917; }\n",
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\nnpm install\nnpm run dev\n```\n",
        ".gitignore": "node_modules/\ndist/\n.env\n",
    },
    "next": {
        "package.json": (
            "{\n  \"name\": \"{{package-dash}}\",\n  \"private\": true,\n  \"version\": \"0.1.0\",\n"
            "  \"scripts\": {\"dev\": \"next dev\", \"build\": \"next build\", \"start\": \"next start\"},\n"
            "  \"dependencies\": {\"next\": \"^15.0.0\", \"react\": \"^18.3.1\", \"react-dom\": \"^18.3.1\"},\n"
            "  \"devDependencies\": {\"typescript\": \"^5.6.3\", \"@types/react\": \"^18.3.12\", \"@types/node\": \"^22.0.0\"}\n}\n"
        ),
        "app/layout.tsx": "export const metadata = { title: \"{{name}}\", description: \"{{description}}\" };\n\nexport default function RootLayout({ children }: { children: React.ReactNode }) {\n  return (\n    <html lang=\"en\">\n      <body>{children}</body>\n    </html>\n  );\n}\n",
        "app/page.tsx": "export default function Page() {\n  return (\n    <main style={{ fontFamily: \"system-ui\", padding: 32 }}>\n      <h1>{{name}}</h1>\n      <p>{{description}}</p>\n    </main>\n  );\n}\n",
        "tsconfig.json": "{\n  \"compilerOptions\": {\"target\": \"ES2021\", \"lib\": [\"dom\", \"es2021\"], \"jsx\": \"preserve\", \"module\": \"esnext\", \"moduleResolution\": \"bundler\", \"strict\": true, \"noEmit\": true, \"esModuleInterop\": true, \"skipLibCheck\": true, \"incremental\": true, \"plugins\": [{\"name\": \"next\"}]},\n  \"include\": [\"next-env.d.ts\", \"**/*.ts\", \"**/*.tsx\", \".next/types/**/*.ts\"],\n  \"exclude\": [\"node_modules\"]\n}\n",
        "next.config.mjs": "/** @type {import('next').NextConfig} */\nconst nextConfig = {};\n\nexport default nextConfig;\n",
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\nnpm install\nnpm run dev\n```\n",
        ".gitignore": "node_modules/\n.next/\n.env\n",
    },
    "node": {
        "package.json": (
            "{\n  \"name\": \"{{package-dash}}\",\n  \"version\": \"0.1.0\",\n  \"type\": \"module\",\n  \"main\": \"src/index.js\",\n"
            "  \"scripts\": {\"start\": \"node src/index.js\", \"test\": \"node --test\"}\n}\n"
        ),
        "src/index.js": "export function greet(name = \"{{name}}\") {\n  return `Hello from ${name}`;\n}\n\nif (import.meta.url === `file://${process.argv[1]}`) {\n  console.log(greet());\n}\n",
        "test/index.test.js": "import test from \"node:test\";\nimport assert from \"node:assert/strict\";\nimport { greet } from \"../src/index.js\";\n\ntest(\"greet\", () => {\n  assert.equal(greet(\"world\"), \"Hello from world\");\n});\n",
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\nnpm start\n```\n",
        ".gitignore": "node_modules/\n.env\n",
    },
    "python-cli": {
        "pyproject.toml": (
            "[build-system]\nrequires = [\"setuptools>=68\"]\nbuild-backend = \"setuptools.build_meta\"\n\n"
            "[project]\nname = \"{{package-dash}}\"\nversion = \"0.1.0\"\ndescription = \"{{description}}\"\nrequires-python = \">=3.10\"\n\n"
            "[project.scripts]\n{{package-dash}} = \"{{package}}.cli:main\"\n\n[tool.setuptools.packages.find]\nwhere = [\"src\"]\n"
        ),
        "src/{{package}}/__init__.py": "\"\"\"{{name}} package.\"\"\"\n\n__version__ = \"0.1.0\"\n",
        "src/{{package}}/cli.py": (
            "import argparse\n\n\n"
            "def build_parser() -> argparse.ArgumentParser:\n"
            "    parser = argparse.ArgumentParser(prog=\"{{package-dash}}\", description=\"{{description}}\")\n"
            "    parser.add_argument(\"name\", nargs=\"?\", default=\"world\")\n"
            "    return parser\n\n\n"
            "def main(argv: list[str] | None = None) -> int:\n"
            "    args = build_parser().parse_args(argv)\n"
            "    print(f\"Hello, {args.name}!\")\n"
            "    return 0\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    raise SystemExit(main())\n"
        ),
        "tests/test_cli.py": (
            "from {{package}}.cli import build_parser\n\n\n"
            "def test_default_name():\n"
            "    assert build_parser().parse_args([]).name == \"world\"\n"
        ),
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\npip install -e .\n{{package-dash}} world\n```\n",
        ".gitignore": ".venv/\n__pycache__/\n*.egg-info/\n.pytest_cache/\n.env\n",
    },
    "python-generic": {
        "main.py": (
            "def greet(name: str = \"world\") -> str:\n"
            "    return f\"Hello, {name}!\"\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    print(greet())\n"
        ),
        "requirements.txt": "pytest>=8\n",
        "tests/test_main.py": "from main import greet\n\n\ndef test_greet():\n    assert greet(\"world\") == \"Hello, world!\"\n",
        "README.md": "# {{name}}\n\n{{description}}\n\n## Run\n\n```bash\npython main.py\n```\n",
        ".gitignore": ".venv/\n__pycache__/\n*.pyc\n.pytest_cache/\n.env\n",
    },
}

TEMPLATE_ALIASES = {
    "python": "python-generic",
    "cli": "python-cli",
    "generic": "python-generic",
    "js": "node",
    "javascript": "node",
    "ts": "react",
}

DEFAULT_GITIGNORE = ".env\n.env.*\n!.env.example\nnode_modules/\ndist/\nbuild/\n.venv/\n__pycache__/\n*.pyc\n.pytest_cache/\n.DS_Store\n.cyphenquial/\n"


def _slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-._")
    if not cleaned or cleaned in {".", ".."} or ".." in cleaned:
        raise ValueError("Project name must contain letters, numbers, dots, dashes or underscores and cannot contain '..'.")
    return cleaned


def _render(template_name: str, name: str, description: str) -> Dict[str, str]:
    key = TEMPLATE_ALIASES.get(template_name.lower(), template_name.lower())
    if key not in TEMPLATES:
        raise ValueError(f"Unknown template {template_name!r}. Available: {', '.join(sorted(TEMPLATES))}")
    slug = _slug(name)
    package = re.sub(r"[^a-zA-Z0-9_]+", "_", slug.replace("-", "_").replace(".", "_")).strip("_").lower()
    if not package or package[0].isdigit():
        package = f"app_{package}" if package else "app"
    package_dash = slug.lower()
    rendered: Dict[str, str] = {}
    for rel, content in TEMPLATES[key].items():
        target = rel.replace("{{package}}", package)
        text = (
            content.replace("{{package-dash}}", package_dash)
            .replace("{{package}}", package)
            .replace("{{name}}", name)
            .replace("{{description}}", description or f"{name} project")
        )
        rendered[target] = text
    return rendered


def _write_files(ws: Workspace, base: Path, files: Dict[str, str], overwrite: bool) -> Dict[str, Any]:
    written: List[str] = []
    backup_root: List[str] = []
    for rel, content in files.items():
        rel_path = rel.replace("\\", "/")
        if rel_path.startswith("/") or ".." in Path(rel_path).parts:
            raise ValueError(f"Unsafe template path: {rel}")
        target = (base / rel_path).resolve()
        try:
            target.relative_to(ws.root)
            target.relative_to(base)
        except ValueError as exc:
            raise ValueError(f"Path escapes project directory: {rel}") from exc
        if target.exists() and not overwrite:
            raise ValueError(f"{ws.rel(target)} already exists; pass overwrite=true to replace template files.")
        if target.exists() and target.is_dir():
            raise ValueError(f"{ws.rel(target)} is a directory.")
        backup = ws.backup(target) if target.exists() else None
        if backup:
            backup_root.append(backup)
        ws.atomic_write(target, content, encoding="utf-8")
        written.append(ws.rel(target))
    return {"files": written, "count": len(written), "backups": backup_root}


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class CreateProjectArgs(ToolArgs):
    name: str = Field(min_length=1, max_length=80)
    template: str = "python-generic"
    parent: str = Field(default=".", description="Workspace-relative parent directory")
    description: str = ""
    overwrite: bool = False


@registry.tool(
    name="create_project",
    description="Create a new project from a built-in template (fastapi, django, flask, react, next, node, python-cli, python-generic). Refuses to overwrite existing projects without explicit permission.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateProjectArgs,
    modifies_filesystem=True,
)
async def create_project(ctx: ToolContext, args: CreateProjectArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    parent = ws.resolve(args.parent)
    _guard_sensitive(ctx, ws, parent)
    if parent.exists() and not parent.is_dir():
        raise ValueError(f"Parent {ws.rel(parent)} is not a directory.")
    slug = _slug(args.name)
    destination = ws.resolve(str(Path(args.parent) / slug) if args.parent != "." else slug)
    _guard_sensitive(ctx, ws, destination)
    files = _render(args.template, args.name.strip(), args.description.strip())
    if destination.exists():
        if destination.is_file():
            raise ValueError(f"{ws.rel(destination)} is a file.")
        existing = [child for child in destination.iterdir() if child.name not in {".git", ".cyphenquial"}]
        if existing and not args.overwrite:
            raise ValueError(f"Project directory {ws.rel(destination)} is not empty; pass overwrite=true to replace template files (existing files are backed up).")
    destination.mkdir(parents=True, exist_ok=True)
    result = _write_files(ws, destination, files, overwrite=args.overwrite or not destination.exists())
    template_key = TEMPLATE_ALIASES.get(args.template.lower(), args.template.lower())
    return {"success": True, "name": args.name, "template": template_key, "path": ws.rel(destination), **result}


class InitializeProjectArgs(ToolArgs):
    path: str = "."
    description: str = ""
    git: bool = True


@registry.tool(
    name="initialize_project",
    description="Initialize an existing directory as a project: add missing README/.gitignore/.cyphenquial.json and optionally git init.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_W,
    risk=RiskLevel.MEDIUM,
    input_schema=InitializeProjectArgs,
    modifies_filesystem=True,
)
async def initialize_project(ctx: ToolContext, args: InitializeProjectArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, base)
    if not base.is_dir():
        raise ValueError("initialize_project expects a directory.")
    created: List[str] = []
    existing: List[str] = []
    info = _project_info(ws, base)
    description = args.description.strip() or f"{base.name} project ({info.get('project_type', 'unknown')})"
    readme = base / "README.md"
    if not readme.exists():
        ws.atomic_write(readme, f"# {base.name}\n\n{description}\n", encoding="utf-8")
        created.append(ws.rel(readme))
    else:
        existing.append(ws.rel(readme))
    gitignore = base / ".gitignore"
    if not gitignore.exists():
        ws.atomic_write(gitignore, DEFAULT_GITIGNORE, encoding="utf-8")
        created.append(ws.rel(gitignore))
    else:
        existing.append(ws.rel(gitignore))
    config = base / ".cyphenquial.json"
    if not config.exists():
        config_payload = {
            "project_name": base.name,
            "project_type": info.get("project_type"),
            "package_manager": info.get("package_manager"),
            "default_agent": "coding",
            "sandbox_image": "node:22-slim" if info.get("package_manager") in {"npm", "pnpm", "yarn", "bun"} else "python:3.12-slim",
        }
        ws.atomic_write(config, json.dumps(config_payload, indent=2) + "\n", encoding="utf-8")
        created.append(ws.rel(config))
    else:
        existing.append(ws.rel(config))
    git_initialized = False
    git_note = ""
    if args.git:
        if (base / ".git").exists() or info.get("is_git_repo"):
            git_note = "Git repository already initialized."
        else:
            git_bin = shutil.which("git")
            if git_bin:
                import asyncio

                proc = await asyncio.create_subprocess_exec(
                    git_bin, "init", cwd=str(base),
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    env={"PATH": os.getenv("PATH", ""), "HOME": os.getenv("HOME", ""), "GIT_TERMINAL_PROMPT": "0"},
                )
                await proc.communicate()
                git_initialized = proc.returncode == 0
                git_note = "Initialized empty Git repository." if git_initialized else "git init failed."
            else:
                git_note = "git is not installed; skipped git init."
    return {
        "success": True,
        "path": ws.rel(base),
        "created": created,
        "existing": existing,
        "project_type": info.get("project_type"),
        "package_manager": info.get("package_manager"),
        "git_initialized": git_initialized,
        "git": git_note,
    }


class DetectStructureArgs(ToolArgs):
    path: str = "."
    max_depth: int = Field(default=3, ge=1, le=8)
    max_entries: int = Field(default=300, ge=1, le=2000)


@registry.tool(
    name="detect_project_structure",
    description="Detect project type, package manager, entrypoints and a bounded directory structure.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_R,
    risk=RiskLevel.LOW,
    input_schema=DetectStructureArgs,
)
async def detect_project_structure(ctx: ToolContext, args: DetectStructureArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    if not base.is_dir():
        raise ValueError("detect_project_structure expects a directory.")
    info = _project_info(ws, base)
    tree: List[str] = []
    truncated = False
    for current, dirnames, filenames in os.walk(base):
        current_path = Path(current)
        depth = len(current_path.relative_to(base).parts)
        dirnames[:] = sorted(
            name for name in dirnames
            if not ws.is_ignored(current_path / name) and not (current_path / name).is_symlink()
        )
        for name in sorted(filenames):
            path = current_path / name
            if ws.is_ignored(path) or path.is_symlink():
                continue
            tree.append(ws.rel(path))
            if len(tree) >= args.max_entries:
                truncated = True
                break
        if truncated or depth >= args.max_depth - 1:
            dirnames[:] = []
        if truncated:
            break
    return {"success": True, **info, "path": ws.rel(base), "tree": tree, "tree_truncated": truncated}


class CreateStructureArgs(ToolArgs):
    path: str = "."
    structure: Dict[str, Any] = Field(description="Nested mapping: string values are file contents, object values are directories")
    overwrite: bool = False


def _expand_structure(prefix: str, node: Dict[str, Any], out: Dict[str, str], depth: int = 0) -> None:
    if depth > 12:
        raise ValueError("Project structure is nested too deeply.")
    for raw_name, value in node.items():
        name = str(raw_name).strip()
        if not name or name in {".", ".."} or "/" in name or "\\" in name or name.startswith("."):
            raise ValueError(f"Invalid path segment: {raw_name!r}")
        rel = f"{prefix}/{name}" if prefix else name
        if isinstance(value, dict):
            _expand_structure(rel, value, out, depth + 1)
        elif value is None:
            out.setdefault(rel + "/.keep", "")
        elif isinstance(value, str):
            out[rel] = value
        else:
            raise ValueError(f"Unsupported structure value for {rel!r}; use a string or nested object.")


@registry.tool(
    name="create_project_structure",
    description="Scaffold a nested directory/file structure from a mapping of paths to contents.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateStructureArgs,
    modifies_filesystem=True,
)
async def create_project_structure(ctx: ToolContext, args: CreateStructureArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path)
    _guard_sensitive(ctx, ws, base)
    files: Dict[str, str] = {}
    _expand_structure("", args.structure, files)
    if len(files) > 500:
        raise ValueError("Refusing to create more than 500 files in one call.")
    if base.exists() and not base.is_dir():
        raise ValueError("Target path is not a directory.")
    dest = ws.resolve(args.path)
    return {"success": True, "path": ws.rel(dest), **_write_files(ws, dest, files, overwrite=args.overwrite)}


class GenerateConfigArgs(ToolArgs):
    path: str = "."
    kind: str = Field(default="cyphenquial", description="cyphenquial | gitignore | env-example | editorconfig")
    overwrite: bool = False


@registry.tool(
    name="generate_project_config",
    description="Generate project configuration files: .cyphenquial.json, .gitignore, .env.example or .editorconfig.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_W,
    risk=RiskLevel.MEDIUM,
    input_schema=GenerateConfigArgs,
    modifies_filesystem=True,
)
async def generate_project_config(ctx: ToolContext, args: GenerateConfigArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, base)
    if not base.is_dir():
        raise ValueError("generate_project_config expects a directory.")
    info = _project_info(ws, base)
    kind = args.kind.lower()
    if kind == "cyphenquial":
        filename = ".cyphenquial.json"
        content = json.dumps(
            {
                "project_name": base.name,
                "project_type": info.get("project_type"),
                "package_manager": info.get("package_manager"),
                "sandbox_image": "node:22-slim" if info.get("package_manager") in {"npm", "pnpm", "yarn", "bun"} else "python:3.12-slim",
                "ignored_directories": ["node_modules", ".venv", "dist", "build"],
            },
            indent=2,
        ) + "\n"
    elif kind == "gitignore":
        filename, content = ".gitignore", DEFAULT_GITIGNORE
    elif kind == "env-example":
        filename = ".env.example"
        content = "# Copy to .env and fill in local values. Never commit real secrets.\n# API_KEY=\n# DATABASE_URL=\n"
    elif kind == "editorconfig":
        filename = ".editorconfig"
        content = "root = true\n\n[*]\ncharset = utf-8\nend_of_line = lf\ninsert_final_newline = true\nindent_style = space\nindent_size = 2\n\n[*.py]\nindent_size = 4\n\n[*.md]\ntrim_trailing_whitespace = false\n"
    else:
        raise ValueError("kind must be one of: cyphenquial, gitignore, env-example, editorconfig")
    target = base / filename
    if target.exists() and not args.overwrite:
        raise ValueError(f"{ws.rel(target)} already exists; pass overwrite=true to replace it.")
    backup = ws.backup(target) if target.exists() else None
    ws.atomic_write(target, content, encoding="utf-8")
    return {"success": True, "path": ws.rel(target), "kind": kind, "backup": backup}


class InstallProjectDepsArgs(ToolArgs):
    path: str = "."
    manager: str = Field(default="auto", description="auto | pip | npm | pnpm | yarn")
    packages: List[str] = Field(default_factory=list, max_length=40)
    timeout_seconds: Optional[float] = Field(default=None, ge=5, le=900)


@registry.tool(
    name="install_project_dependencies",
    description="Install dependencies for a project inside the Docker sandbox with network access. Requires approval.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_INSTALL,
    risk=RiskLevel.HIGH,
    input_schema=InstallProjectDepsArgs,
    timeout_seconds=950.0,
)
async def install_project_dependencies(ctx: ToolContext, args: InstallProjectDepsArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    if not base.is_dir():
        raise ValueError("Expected a project directory.")
    rel_cwd = ws.rel(base) or "."
    manager = args.manager.lower()
    if manager == "auto":
        manager = "npm" if (base / "package.json").is_file() and not ((base / "requirements.txt").is_file() or (base / "pyproject.toml").is_file()) else "pip"
    for package in args.packages:
        if not package or package.startswith("-") or any(ch in package for ch in " ;|&$`><\n"):
            raise ValueError(f"Unsafe package specifier: {package!r}")
    import shlex

    quoted = " ".join(shlex.quote(p) for p in args.packages)
    if manager == "pip":
        if args.packages:
            command = f"pip install --no-cache-dir --target .cyphenquial/deps {quoted}"
        elif (base / "requirements.txt").is_file():
            command = "pip install --no-cache-dir --target .cyphenquial/deps -r requirements.txt"
        elif (base / "pyproject.toml").is_file():
            command = "pip install --no-cache-dir --target .cyphenquial/deps ."
        else:
            raise ValueError("No requirements.txt or pyproject.toml found; provide packages explicitly.")
        image = os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")
    elif manager in {"npm", "pnpm", "yarn"}:
        if args.packages:
            verb = "install" if manager == "npm" else "add"
            command = f"{manager} {verb} {quoted}"
        else:
            command = f"{manager} install"
        image = os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
    else:
        raise ValueError("manager must be auto, pip, npm, pnpm or yarn.")
    env = {"PIP_DISABLE_PIP_VERSION_CHECK": "1", "npm_config_update_notifier": "false"}
    result = await _run(ctx, command, rel_cwd, args.timeout_seconds, True, env, image=image, tool_timeout=900.0)
    result["manager"] = manager
    result["command"] = command
    result["project_path"] = rel_cwd
    return result


class RunProjectArgs(ToolArgs):
    path: str = "."
    command: Optional[str] = None
    port: Optional[int] = Field(default=None, ge=1024, le=65535)


@registry.tool(
    name="run_project",
    description="Start the project as a long-running managed Docker container and return its container name and local URL. Requires approval.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_EXEC,
    risk=RiskLevel.HIGH,
    input_schema=RunProjectArgs,
    timeout_seconds=240.0,
)
async def run_project(ctx: ToolContext, args: RunProjectArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    if not base.is_dir():
        raise ValueError("Expected a project directory.")
    rel_cwd = ws.rel(base) or "."
    command = args.command
    image: Optional[str] = None
    if not command:
        command, image = detect_run_command(ws, base)
        if command.startswith("echo "):
            raise ValueError("No runnable entrypoint detected; pass command explicitly.")
    sandbox = get_sandbox()
    if not await sandbox.available():
        raise RuntimeError("Docker is not available; cannot start a managed project container.")
    if image:
        error = await sandbox.ensure_image(image, timeout=300)
        if error:
            raise RuntimeError(error)
    result = await sandbox.start_service(workspace=ws.root, command=command, cwd=rel_cwd, image=image, port=args.port)
    if not result.get("success"):
        return {"success": False, "error": result.get("error", "failed to start container"), "command": command}
    return {"success": True, "command": command, "project_path": rel_cwd, **result}


class StopProjectArgs(ToolArgs):
    container_name: str = Field(min_length=1, description="Container name returned by run_project (starts with cq-project-)")


@registry.tool(
    name="stop_project",
    description="Stop and remove a project container started by run_project.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_EXEC,
    risk=RiskLevel.MEDIUM,
    input_schema=StopProjectArgs,
)
async def stop_project(ctx: ToolContext, args: StopProjectArgs) -> Dict[str, Any]:
    sandbox = get_sandbox()
    if not await sandbox.available():
        raise RuntimeError("Docker is not available.")
    result = await sandbox.stop_service(args.container_name)
    return {"success": bool(result.get("success")), "container_name": args.container_name, "output": result.get("output"), "error": result.get("error")}


class ProjectLogsArgs(ToolArgs):
    container_name: str = Field(min_length=1)
    tail: int = Field(default=200, ge=1, le=2000)


@registry.tool(
    name="inspect_project_logs",
    description="Read recent logs from a project container started by run_project.",
    category=ToolCategory.PROJECTS,
    permissions=PROJ_EXEC,
    risk=RiskLevel.LOW,
    input_schema=ProjectLogsArgs,
)
async def inspect_project_logs(ctx: ToolContext, args: ProjectLogsArgs) -> Dict[str, Any]:
    sandbox = get_sandbox()
    if not await sandbox.available():
        raise RuntimeError("Docker is not available.")
    result = await sandbox.service_logs(args.container_name, tail=args.tail)
    return {"success": bool(result.get("success")), "container_name": args.container_name, "logs": result.get("logs", ""), "error": result.get("error")}

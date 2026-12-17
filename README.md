# Cyphenquial

A free, open-source desktop client for local LLMs running in [Ollama](https://ollama.com).
No accounts, no plans, no telemetry — your prompts and conversations never leave
your machine.

> **Status:** working local prototype. The React UI talks to a small FastAPI
> bridge in `backend/`, which streams chats and model downloads from a local
> Ollama server. Everything stays on your machine.

## Stack

- [Tauri v2](https://tauri.app) + [Vite](https://vite.dev)
- React 18 + TypeScript
- Tailwind CSS
- [lucide-react](https://lucide.dev) icons
- Urbanist, bundled locally (no CDN fonts)

## Requirements

- Node.js 20+
- Python 3.9+ (for the FastAPI bridge)
- Rust (stable) and the [Tauri prerequisites](https://tauri.app/start/prerequisites/)
- [Ollama](https://ollama.com/download) running locally

## Getting started

```bash
# 1. Install frontend dependencies
npm install

# 2. Create the backend virtualenv and install its dependencies
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt

# 3. Start the local backend (terminal 1)
npm run backend
# → http://127.0.0.1:8000

# 4. Start the desktop app (terminal 2)
npm run tauri dev
```

The first `tauri dev` compiles the Rust shell, which can take a few minutes.

### Browser-only preview

The entire UI also runs in a normal browser. Start the backend as above, then:

```bash
npm run dev
# → http://127.0.0.1:1420
```

### Models

The backend lists whatever is installed in Ollama. In a real setup:

```bash
ollama pull qwen3:4b        # small, fast default
ollama pull llama3.2:3b
ollama serve                # if it is not already running
```

Then use **Pull model** in the app or the composer's model selector. Pulls are
streamed from Ollama and show real progress.

## What works

- Warm off-white / peach shell in light mode and a warm charcoal dark mode,
  with a persisted Light / Dark / System theme preference and reduced-motion
  support.
- Sidebar with brand, New chat, search, recents, and routes for Home, Chats,
  Projects, Tasks, Agents, Tools, Models, Memory, and Settings. The sidebar
  collapses to an icon rail.
- Home hero with a live runtime chip, preset pills (Chat, Tasks, Design, Code,
  Research, Writing), composer, quick-start cards, and a compact model row.
- Composer with model selector, Web search chip wired to the backend search
  tool, attachments UI, voice toggle, streaming toggle (buffers when off), and
  Enter-to-send. Sending is blocked until a model is selected; real backend
  errors are surfaced instead of a generic message.
- Streaming chat from your local Ollama instance with stop, auto-scroll, copy,
  and Qwen3 thinking-tag stripping. Preset, model, stream toggle, and memories
  persist locally; memories are injected into the chat system prompt.
- Projects shows a live workspace snapshot (languages, frameworks,
  entrypoints, git state); Tasks flattens real tasks across agent runs with
  status filters and a waiting-approval banner.
- Agents launches planner-routed runs on a local LangGraph runtime, lists
  pending approvals, and shows the 7 agent profiles. Agent runs have a live
  timeline of tasks, thoughts, tool calls, approvals, and an event log, with
  approve/reject and cancel controls.
- Tools lists the full 89-tool catalog with category and agent filters, a
  schema-driven direct runner, approval cards for high-risk calls, and JSON
  results.
- Models shows installed-model tiles, active-model switching, and a pull modal
  with real download progress that keeps running (and can be cancelled or
  dismissed) if the modal is closed.
- Memory and Settings are backed by real local state: memories CRUD, default
  preset, streaming, appearance, connection status, offline mode, and clearing
  chats.

## Architecture

```
src/
  components/   Sidebar, TopBar, Hero, PresetTabs, Composer, ModelRow,
                ChatView, StatusCard, PullModelModal, StatusBits, shared controls
  pages/        Home, Chats, Projects, Tasks, Agents, AgentRun, Tools,
                Models, Memory, Settings
  lib/          api.ts (backend client), app-context.tsx, presets.ts,
                theme.ts, constants.ts, format.ts
  styles/       globals.css (warm token palette, app canvas, primitives)
  assets/fonts/ Urbanist woff2 subsets + OFL license
backend/        FastAPI bridge to Ollama (main.py, requirements.txt)
  runtime/      Local LangGraph + LangChain agent tool runtime
  tests/        pytest suite for policy, executor, tools, and agent runs
src-tauri/      Tauri v2 shell, config, icons, capabilities
```

## Backend

`backend/main.py` is a thin FastAPI layer between the UI and Ollama:

| Endpoint      | Purpose                                                        |
| ------------- | -------------------------------------------------------------- |
| `GET /health` | Backend + Ollama availability and Ollama version.              |
| `GET /models` | Ollama's installed models, passed through unchanged.           |
| `POST /chat`  | Streams a chat reply as SSE (`{token}` … `{done}`/`{error}`).   |
| `POST /pull`  | Pulls a model from the Ollama library with aggregate progress. |
| `POST /search`| Web search for the composer Web chip / search tool.            |

The frontend calls it through `src/lib/api.ts`; components never talk to
Ollama directly. Defaults:

- Backend: `http://127.0.0.1:8000`, override with `VITE_BACKEND_URL`.
- Ollama: `http://127.0.0.1:11434`, override with the `OLLAMA_URL` env var
  when starting the backend.

Run the backend with `npm run backend` (after creating `backend/.venv`), or
directly:

```bash
backend/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

CORS allows local Vite origins and the Tauri app origin. The packaged app's CSP
in `src-tauri/tauri.conf.json` also permits requests to port 8000.

### Agent tool runtime (`/api`)

The runtime under `backend/runtime/` is a LangGraph state machine with a
centralized tool registry (89 tools across code, documents, filesystem, git,
projects, search, terminal, testing, and web), Pydantic schemas, a permission
policy with LOW/MEDIUM/HIGH/CRITICAL risk levels, an approval store, an audit
log (`.cyphenquial/audit.jsonl`), and a Docker sandbox for terminal commands.

| Endpoint                         | Purpose                                                   |
| -------------------------------- | --------------------------------------------------------- |
| `GET /api/runtime/info`          | Sandbox status, workspace root, tool count.               |
| `GET /api/tools`                 | Tool catalog; filter by `category` or `agent`.            |
| `POST /api/tools/execute`        | Run a tool directly; high/critical returns an approval.   |
| `GET /api/agents`, `/agents/{id}`| Agent profiles and their hard permission caps.            |
| `POST /api/agent/run` (`/runs`)  | Start a run: `{request, model, workspace?, max_tasks?, agent?}`. |
| `GET /api/runs`, `/runs/{id}`    | Run list and detail snapshot (tasks, steps, approvals).   |
| `GET /api/runs/{id}/events`      | Run event stream (SSE, or JSON with `follow=false`).      |
| `POST /api/runs/{id}/cancel`     | Cancel an active run.                                     |
| `GET /api/approvals`             | Pending/decided approvals; filter by `status`, `kind`, `run_id`. |
| `POST /api/approvals/{id}`       | Approve or reject: `{decision: "approve" \| "reject", reason?}`. |
| `GET /api/audit`                 | Recent audit events.                                      |

Graph flow: `plan → dispatch → (agent_step → execute_calls → approval_wait)` or
`run_parallel` for independent read-only tasks, then `finalize`. Agents return
JSON decisions (`thought`, `done`, `summary`, `calls`) so the runtime executes
tools itself; agents cannot self-approve or exceed the permissions of their
profile. HIGH and CRITICAL tool calls pause the graph through a LangGraph
`interrupt` and resume only after `POST /api/approvals/{id}`.

Agent profiles: `orchestrator`, `planner`, `coding`, `document`, `research`,
`testing`, and `reviewer`. The planner routes each task to one of them.

Terminal/tool execution runs in a short-lived Docker container with only the
workspace mounted, `--cap-drop ALL`, a read-only root filesystem, memory/CPU
limits, timeouts, and output caps; network is disabled unless the call is
approved for it. Image defaults are `python:3.12-slim` / `node:22-slim`
(override with `CYPHENQUIAL_SANDBOX_IMAGE`, or `CYPHENQUIAL_PYTHON_IMAGE` /
`CYPHENQUIAL_NODE_IMAGE`). Start the backend from the workspace root you want
the policy to allow by default.

Run the runtime tests with:

```bash
python -m pytest -q          # or backend/.venv312/bin/python -m pytest -q
```

## Privacy

- Fully offline except for explicit actions: chat and model pulls go only to
  your local Ollama; the Web search chip calls the configured search endpoint.
  Fonts and icons are bundled; no remote scripts, styles, or images load by
  default.
- No analytics, telemetry, accounts, or payment surface.
- Runtime runs, approvals, and audit events live in memory or in the local
  `.cyphenquial/` folder under your workspace. Conversations live in memory for
  the current session only; memories are stored in your browser's local storage
  and can be edited or deleted in Memory. Clearing chats is in Settings.

## Contributing

Bug reports and pull requests are welcome. Please keep the UI flat, the
dependencies small, and the interaction states accessible (visible focus rings,
semantic buttons, aria labels on icon-only controls).

## License

[MIT](./LICENSE). Urbanist is licensed under the SIL Open Font License 1.1
(see `src/assets/fonts/OFL.txt`).

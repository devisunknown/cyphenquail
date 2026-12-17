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

- Flat, minimal interface: plain white in light mode, minimal dark in dark mode,
  with a persisted Light / Dark / System theme preference and reduced-motion
  support.
- Live connection status, installed models, and streaming chat from your local
  Ollama instance through the FastAPI bridge.
- Sidebar routes: Chats, Models, Memory, Tools, Settings; About opens GitHub.
  The sidebar button collapses it to an icon rail.
- Preset tabs (Chat, Tasks, Design, Code, Research, Writing) set the system
  prompt used for the next reply.
- Composer with model selector (keyboard accessible), attachments UI, voice
  toggle, tool chips, and Enter-to-send.
- Real token streaming with a working stop button, auto-scroll, copy-response,
  and a pinned composer in chat view.
- Installed-model tiles, active-model switching, and a pull-model modal with
  real download progress and cancellation.
- Local mock lists for chats, memory, and tools; settings for connection
  status, simulated offline mode, default preset, appearance, and clearing
  chats.

## Architecture

```
src/
  components/   Sidebar, TopBar, Hero, PresetTabs, Composer, ModelRow,
                ChatView, StatusCard, PullModelModal, shared controls
  pages/        Home, Chats, Models, Memory, Tools, Settings
  lib/          api.ts (backend client), app-context.tsx, presets.ts,
                theme.ts, constants.ts, format.ts
  styles/       globals.css (light/dark tokens, flat primitives)
  assets/fonts/ Urbanist woff2 subsets + OFL license
backend/        FastAPI bridge to Ollama (main.py, requirements.txt)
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

## Privacy

- Fully offline. Fonts and icons are bundled; no remote scripts, styles, or
  images are loaded.
- No analytics, telemetry, accounts, or payment surface.
- Conversations live in memory for the current session only. Clearing them is
  in Settings.

## Contributing

Bug reports and pull requests are welcome. Please keep the UI flat, the
dependencies small, and the interaction states accessible (visible focus rings,
semantic buttons, aria labels on icon-only controls).

## License

[MIT](./LICENSE). Urbanist is licensed under the SIL Open Font License 1.1
(see `src/assets/fonts/OFL.txt`).

Build the frontend for "Cyphenquial Harness", an open-source desktop client for
local LLMs running in Ollama. The attached screenshot is the visual reference.
Recreate its layout, spacing, radii, colors, shadows, and typography as closely
as possible, adapted to the content described below.

## Stack
Tauri v2 + Vite + React + TypeScript + Tailwind CSS. Icons: lucide-react.
Dependencies: react, react-router, tailwind, lucide-react only. No backend yet.
Mock all data behind a service layer (see Architecture).

## Product
Free, open source, no accounts, no payments, no plans, no analytics or telemetry.
It talks to a local Ollama server. Set APP_NAME = "Cyphenquial" as one constant.
Build it flat (the screenshot shows the app tilted in perspective; ignore that).

## Visual language
- Soft glassmorphism on a pastel gradient: diagonal gradient from periwinkle/
  lavender (top-left) through pale blue to soft pink/peach (bottom).
- Cards: white at ~70-85% opacity, backdrop-blur, 20-28px radii, large soft
  shadows, 1px translucent white border. Pills use full radius.
- Font: rounded geometric sans (Urbanist, Outfit, or Plus Jakarta Sans), bundled
  locally. Bold headings, medium nav labels.
- Near-black (#2a2a2a) for primary pills/buttons. Active tab: blue-to-lavender
  gradient.
- All tokens (colors, radii, shadows, spacing) live in tailwind.config + CSS vars.
- Use few, large blur layers (not blur on every card) to keep GPU/RAM use low.

## Layout (desktop, min window 1000x650)

1. Left sidebar (~190-200px) in a frosted panel:
   - Logo pill: dark rounded rectangle with logo mark, "Cyphenquial", and a
     hamburger icon on the right.
   - Two tiles side by side: "New chat" (plus icon, dashed border) and
     "Memory" (brain/database icon, chevron on the right).
   - Nav list (config-driven array, each item a white rounded card with icon +
     label): Chats, Models, Memory, Tools, Settings, About (opens the GitHub repo).
   - Bottom: compact status card showing Ollama running / not running, active
     model name, and a "Start Ollama" or "Open download page" button when it is
     down.

2. Top bar:
   - Search pill with magnifier icon ("Search chats" placeholder). A dark
     "+ New chat" button sits inside the right end of the pill.
   - Right: two circular icon buttons (history, settings) and a simple local
     profile chip (initial or avatar + display name). No login.

3. Hero (centered, shown when a chat is empty):
   - Glossy iridescent glass orb (blue/pink/purple). Build it as an original
     asset with layered radial gradients/SVG. Do not reuse any image from the
     reference.
   - Two-line bold heading: "Welcome to Cyphenquial" / "Your local AI, running
     on your machine".

4. Preset tabs (row of 6 square cards): Chat (active, gradient), Tasks, Design,
   Code, Research, Writing. Icon above the label. Each tab applies a system-prompt
   preset; they are not separate bots.

5. Composer card:
   - Top row: model selector dropdown on the left (shows the active model, e.g.
     "qwen3:4b"); on the right a status dot + "Local · Ollama" (green when
     connected, red when not).
   - Input row: "+" attach button, text input with placeholder
     'Example: "Explain quantum computing in simple terms"', circular mic button,
     dark circular send button.
   - Bottom chips (toggleable): "Deep Research" (dark when on), "Make an Image",
     "Search", and a link-icon chip.

6. "Installed Models" section: a horizontal row of rounded square tiles built from
   listModels() (model name + size). Clicking a tile sets the active model. The
   last tile is "+ Pull model", which opens a modal with a model-name input and a
   progress bar (mocked for now). The row scrolls horizontally on overflow.

## Interactions
- Working hover/pressed/focus states, active preset tab, and chip toggles.
- Sidebar items are routes (react-router) with simple placeholder pages
  (Models and Memory should show basic mock lists).
- Sending a message switches the hero to a chat view: user and assistant bubbles,
  streaming-token rendering, stop button while generating, composer pinned to the
  bottom, auto-scroll. Same glass styling.
- Transitions are subtle only (150-250ms). No animation libraries.

## Architecture
- src/components: Sidebar, TopBar, Hero, PresetTabs, Composer, ModelRow, ChatView,
  StatusCard, PullModelModal.
- src/pages, src/lib, src/styles.
- src/lib/api.ts exposes typed functions, mocked for now:
  `streamChat(messages, model, options)` as an async generator that yields tokens,
  `listModels()`, `getOllamaStatus()`, `pullModel(name)` (progress callback).
  Keep the base URL in one constant so a FastAPI backend at 127.0.0.1 with SSE
  streaming can replace the mocks later without touching components.
- Tauri config: title "Cyphenquial", default window 1280x800, min 1000x650,
  resizable. No sidecar yet.

## Constraints
- Fully offline: no CDN fonts, scripts, or remote images.
- Works in macOS WebKit and Windows WebView2. Provide a solid translucent
  fallback where backdrop-filter is unsupported.
- Accessible: semantic buttons, visible focus rings, aria-labels on icon-only
  buttons, keyboard navigation for the model selector and modal.
- Add an MIT LICENSE and a README (install Ollama, pull a model, `npm run tauri dev`).

## Done when
At 1280x800, next to the screenshot, spacing, proportions, colors, and typography
are visually very close, all interactions above work against the mocks, and
`npm run tauri dev` runs without errors. Report anything you could not match.
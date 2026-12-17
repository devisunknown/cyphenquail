import { useEffect, useState, type ReactNode } from "react";
import {
  Cpu,
  ExternalLink,
  Globe,
  Info,
  Monitor,
  Moon,
  Palette,
  RotateCw,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { Switch } from "../components/Switch";
import { useApp } from "../lib/app-context";
import { BACKEND_BASE_URL, OLLAMA_BASE_URL } from "../lib/api";
import { APP_NAME, GITHUB_URL } from "../lib/constants";
import { PRESETS, type PresetId } from "../lib/presets";
import type { ThemeMode } from "../lib/theme";
import { cn } from "../lib/format";

const THEMES: { id: ThemeMode; label: string; icon: LucideIcon }[] = [
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "system", label: "System", icon: Monitor },
];

function Section({
  title,
  icon: Icon,
  children,
}: {
  title: string;
  icon: LucideIcon;
  children: ReactNode;
}) {
  return (
    <section className="rounded-[12px] border border-line bg-surface p-3">
      <div className="mb-1 flex items-center gap-2 px-2 pt-1">
        <Icon size={13} strokeWidth={2.3} className="text-ink-faint" />
        <h2 className="text-[10px] font-extrabold uppercase tracking-[0.13em] text-ink-muted">
          {title}
        </h2>
      </div>
      <div className="flex flex-col">{children}</div>
    </section>
  );
}

function Row({
  label,
  description,
  children,
}: {
  label: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-center gap-3 rounded-[8px] px-2 py-2.5 transition hover:bg-subtle">
      <div className="min-w-0 flex-1">
        <p className="text-[12px] font-bold text-ink">{label}</p>
        {description ? (
          <p className="mt-0.5 text-[10.5px] font-medium leading-relaxed text-ink-muted">
            {description}
          </p>
        ) : null}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

export function SettingsPage() {
  const {
    status,
    statusLoading,
    refreshStatus,
    simulateOffline,
    setSimulateOffline,
    activePreset,
    setActivePreset,
    activeModel,
    chats,
    clearChats,
    theme,
    setTheme,
    webSearchEnabled,
    setWebSearchEnabled,
    firecrawlKey,
    setFirecrawlKey,
  } = useApp();

  const [streamResponses, setStreamResponses] = useState(true);
  const [confirmingClear, setConfirmingClear] = useState(false);

  useEffect(() => {
    if (!confirmingClear) return;
    const timer = window.setTimeout(() => setConfirmingClear(false), 3500);
    return () => window.clearTimeout(timer);
  }, [confirmingClear]);

  const running = Boolean(status?.running);

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[820px] px-1 pb-6">
        <PageHeader
          title="Settings"
          subtitle="Preferences live on this device. No account, no sync, no telemetry — ever."
        />

        <div className="flex flex-col gap-2.5">
          <Section title="Connection" icon={Cpu}>
            <Row label="Ollama">
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border border-line bg-subtle px-2.5 py-1 text-[10px] font-bold",
                  running ? "text-good" : "text-bad",
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    !status ? "bg-warn" : running ? "bg-good" : "bg-bad",
                  )}
                />
                {!status
                  ? "Checking…"
                  : running
                    ? `Running${status.version ? ` · v${status.version}` : ""}`
                    : "Not reachable"}
              </span>
            </Row>

            <Row
              label="Backend"
              description="Local FastAPI bridge that streams chats and model pulls from Ollama."
            >
              <input
                type="text"
                readOnly
                value={BACKEND_BASE_URL}
                aria-label="Backend URL"
                className="h-8 w-[190px] rounded-full border border-line bg-surface px-3 font-mono text-[10px] font-semibold text-ink-muted outline-none transition focus-visible:ring-2 focus-visible:ring-ink/10"
              />
            </Row>

            <Row
              label="Ollama endpoint"
              description="Reached through the backend above. Override with OLLAMA_URL when starting it."
            >
              <input
                type="text"
                readOnly
                value={status?.baseUrl ?? OLLAMA_BASE_URL}
                aria-label="Ollama base URL"
                className="h-8 w-[190px] rounded-full border border-line bg-surface px-3 font-mono text-[10px] font-semibold text-ink-muted outline-none transition focus-visible:ring-2 focus-visible:ring-ink/10"
              />
            </Row>

            <Row
              label="Simulate Ollama offline"
              description="Preview the disconnected state in the sidebar and composer."
            >
              <Switch
                checked={simulateOffline}
                onChange={setSimulateOffline}
                label="Simulate Ollama offline"
              />
            </Row>

            <Row label="Re-check connection">
              <button
                type="button"
                onClick={() => void refreshStatus()}
                className="flex h-8 items-center gap-1.5 rounded-full border border-line bg-surface px-3 text-[10.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
              >
                <RotateCw
                  size={11}
                  strokeWidth={2.4}
                  className={cn(statusLoading && "animate-spin")}
                />
                Refresh
              </button>
            </Row>
          </Section>

          <Section title="Chat" icon={SlidersHorizontal}>
            <Row
              label="Default preset"
              description="Applied to new chats. You can switch it any time from the home screen."
            >
              <select
                value={activePreset}
                onChange={(event) =>
                  setActivePreset(event.target.value as PresetId)
                }
                aria-label="Default preset"
                className="h-8 rounded-full border border-line bg-surface pl-3 pr-6 text-[10.5px] font-bold text-ink outline-none transition hover:bg-subtle focus-visible:ring-2 focus-visible:ring-ink/10"
              >
                {PRESETS.map((preset) => (
                  <option key={preset.id} value={preset.id}>
                    {preset.label}
                  </option>
                ))}
              </select>
            </Row>

            <Row
              label="Stream responses"
              description="Render tokens as they arrive instead of waiting for the full reply."
            >
              <Switch
                checked={streamResponses}
                onChange={setStreamResponses}
                label="Stream responses"
              />
            </Row>

            <Row label="Active model">
              <span className="rounded-full bg-subtle px-2.5 py-1 text-[10px] font-bold text-ink-muted">
                {activeModel?.name ?? "None"}
              </span>
            </Row>
          </Section>

          <Section title="Firecrawl" icon={Globe}>
            <Row
              label="API key"
              description="Required for web search. Stored only on this device — paste it when you have one from firecrawl.dev."
            >
              <input
                type="password"
                value={firecrawlKey}
                onChange={(event) => setFirecrawlKey(event.target.value)}
                placeholder="fc-…"
                aria-label="Firecrawl API key"
                autoComplete="off"
                className="h-8 w-[190px] rounded-full border border-line bg-surface px-3 font-mono text-[10px] font-semibold text-ink outline-none transition focus-visible:ring-2 focus-visible:ring-ink/10"
              />
            </Row>

            <Row
              label="Get a key"
              description="Firecrawl handles the live web searches; the free tier is plenty for chat."
            >
              <a
                href="https://www.firecrawl.dev/"
                target="_blank"
                rel="noreferrer"
                className="flex h-8 items-center gap-1.5 rounded-full border border-line bg-surface px-3 text-[10.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
              >
                firecrawl.dev
                <ExternalLink size={10} strokeWidth={2.4} />
              </a>
            </Row>

            <Row
              label="Web search in new messages"
              description="Runs before each reply when the tool is enabled on the Tools page."
            >
              <Switch
                checked={webSearchEnabled}
                onChange={setWebSearchEnabled}
                label="Web search in new messages"
              />
            </Row>
          </Section>

          <Section title="Appearance" icon={Palette}>
            <Row
              label="Theme"
              description="Switch between a plain white canvas and a minimal dark one, or follow the system."
            >
              <div
                role="group"
                aria-label="Theme"
                className="flex items-center gap-0.5 rounded-full border border-line bg-surface p-0.5"
              >
                {THEMES.map((option) => {
                  const Icon = option.icon;
                  const active = theme === option.id;
                  return (
                    <button
                      key={option.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setTheme(option.id)}
                      title={`${option.label} theme`}
                      className={cn(
                        "flex h-7 items-center gap-1 rounded-full px-2.5 text-[10px] font-bold transition",
                        active
                          ? "bg-solid text-solid-ink"
                          : "text-ink-muted hover:bg-subtle hover:text-ink",
                      )}
                    >
                      <Icon size={11} strokeWidth={2.2} />
                      {option.label}
                    </button>
                  );
                })}
              </div>
            </Row>
          </Section>

          <Section title="Privacy & data" icon={ShieldCheck}>
            <Row
              label="Keep chats on this machine"
              description="Conversations live in memory for this session only. Nothing is uploaded."
            >
              <span className="rounded-full bg-subtle px-2.5 py-1 text-[10px] font-bold text-ink-muted">
                {chats.length} saved
              </span>
            </Row>

            <Row
              label="Clear all chats"
              description="Removes every conversation from this session. This cannot be undone."
            >
              <button
                type="button"
                disabled={chats.length === 0}
                onClick={() => {
                  if (!confirmingClear) {
                    setConfirmingClear(true);
                    return;
                  }
                  clearChats();
                  setConfirmingClear(false);
                }}
                className={cn(
                  "flex h-8 items-center gap-1.5 rounded-full border px-3 text-[10.5px] font-bold transition active:scale-95 disabled:pointer-events-none disabled:opacity-40",
                  confirmingClear
                    ? "border-transparent bg-bad text-white"
                    : "border-bad/25 bg-bad/10 text-bad hover:bg-bad/15",
                )}
              >
                <Trash2 size={11} strokeWidth={2.3} />
                {confirmingClear ? "Confirm clear" : "Clear chats"}
              </button>
            </Row>
          </Section>

          <Section title="About" icon={Info}>
            <Row label={APP_NAME} description="Open source desktop client for local LLMs.">
              <span className="rounded-full bg-subtle px-2.5 py-1 text-[10px] font-bold text-ink-muted">
                v0.1.0 · MIT
              </span>
            </Row>

            <Row label="Source code" description="Report issues, read the roadmap, or contribute.">
              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noreferrer"
                className="flex h-8 items-center gap-1.5 rounded-full border border-line bg-surface px-3 text-[10.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
              >
                GitHub
                <ExternalLink size={10} strokeWidth={2.4} />
              </a>
            </Row>
          </Section>
        </div>
      </div>
    </div>
  );
}

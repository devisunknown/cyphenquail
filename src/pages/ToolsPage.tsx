import { useState } from "react";
import {
  FileText,
  Globe,
  Image as ImageIcon,
  Info,
  Mic,
  Sparkles,
  Terminal,
  type LucideIcon,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { Switch } from "../components/Switch";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";

interface ToolDefinition {
  id: string;
  name: string;
  description: string;
  badge: string;
  icon: LucideIcon;
}

const TOOLS: ToolDefinition[] = [
  {
    id: "web",
    name: "Web search",
    description: "Search the live web with Firecrawl before the model replies. Needs an API key in Settings.",
    badge: "Firecrawl",
    icon: Globe,
  },
  {
    id: "research",
    name: "Deep research",
    description: "Run a longer, multi-step pass and return a short source summary.",
    badge: "Long run",
    icon: Sparkles,
  },
  {
    id: "image",
    name: "Image generation",
    description: "Describe a picture and render it with a local diffusion model.",
    badge: "GPU",
    icon: ImageIcon,
  },
  {
    id: "code",
    name: "Code runner",
    description: "Execute small snippets in an isolated sandbox and show the output.",
    badge: "Sandbox",
    icon: Terminal,
  },
  {
    id: "files",
    name: "File reader",
    description: "Attach text and PDF files so the model can read them locally.",
    badge: "Local files",
    icon: FileText,
  },
  {
    id: "voice",
    name: "Voice input",
    description: "Dictate prompts with on-device speech recognition.",
    badge: "On-device",
    icon: Mic,
  },
];

export function ToolsPage() {
  const { webSearchEnabled, setWebSearchEnabled } = useApp();
  const [enabled, setEnabled] = useState<Record<string, boolean>>(() => ({
    web: webSearchEnabled,
    research: false,
    image: false,
    code: false,
    files: true,
    voice: true,
  }));

  const toggleTool = (id: string, next: boolean) => {
    setEnabled((current) => ({ ...current, [id]: next }));
    if (id === "web") setWebSearchEnabled(next);
  };

  const enabledCount = TOOLS.filter((tool) => enabled[tool.id]).length;

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[860px] px-1 pb-6">
        <PageHeader
          title="Tools"
          subtitle="Capabilities you can hand to the model. Tools run through the local runtime — nothing is proxied through a server."
          actions={
            <span className="rounded-full border border-line bg-surface px-3 py-1.5 text-[10px] font-bold text-ink-muted">
              {enabledCount} of {TOOLS.length} on
            </span>
          }
        />

        <div className="mb-3 flex items-start gap-2.5 rounded-[10px] border border-line bg-subtle p-3">
          <Info
            size={14}
            strokeWidth={2.2}
            className="mt-0.5 shrink-0 text-ink-faint"
          />
          <p className="text-[10.5px] font-medium leading-relaxed text-ink-muted">
            Web search runs through Firecrawl — add your key in Settings →
            Firecrawl. The other toggles are wired to local UI state in this
            build; their execution arrives with the local backend.
          </p>
        </div>

        <div className="grid gap-2.5 md:grid-cols-2">
          {TOOLS.map((tool) => {
            const Icon = tool.icon;
            const isOn = enabled[tool.id];
            return (
              <div
                key={tool.id}
                className={cn(
                  "flex items-start gap-3 rounded-[10px] border p-3 transition duration-200",
                  isOn
                    ? "border-ink/40 bg-subtle"
                    : "border-line bg-surface hover:border-line-strong hover:bg-subtle",
                )}
              >
                <span
                  className={cn(
                    "grid h-10 w-10 shrink-0 place-items-center rounded-[8px] transition",
                    isOn
                      ? "bg-surface text-ink"
                      : "bg-subtle text-ink-muted",
                  )}
                >
                  <Icon size={17} strokeWidth={2.1} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <h2 className="truncate text-[12.5px] font-bold text-ink">
                      {tool.name}
                    </h2>
                    <span className="shrink-0 rounded-full bg-surface px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-[0.07em] text-ink-faint">
                      {tool.badge}
                    </span>
                  </div>
                  <p className="mt-1 text-[10.5px] font-medium leading-relaxed text-ink-muted">
                    {tool.description}
                  </p>
                </div>
                <Switch
                  checked={isOn}
                  onChange={(next) => toggleTool(tool.id, next)}
                  label={`Enable ${tool.name}`}
                />
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

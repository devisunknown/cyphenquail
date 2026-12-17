import { useNavigate } from "react-router";
import {
  ArrowUpRight,
  FileText,
  ListChecks,
  ScanSearch,
  ShieldCheck,
  Plus,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useApp } from "../lib/app-context";
import { ChatView } from "../components/ChatView";
import { Composer } from "../components/Composer";
import { Hero } from "../components/Hero";
import { ModelRow } from "../components/ModelRow";
import type { PresetId } from "../lib/presets";

interface QuickStart {
  id: string;
  title: string;
  description: string;
  prompt: string;
  preset: PresetId;
  icon: LucideIcon;
}

const QUICK_START: QuickStart[] = [
  {
    id: "summarize",
    title: "Summarize the workspace",
    description: "Get a plain-language map of the project and where to start reading.",
    prompt:
      "Summarize this workspace: what the project is, how it is organized, and where I should start reading. Do not modify any files.",
    preset: "research",
    icon: ScanSearch,
  },
  {
    id: "review",
    title: "Review the code",
    description: "Ask an agent to inspect the codebase for bugs and risky patterns.",
    prompt:
      "Review this workspace for code quality issues and likely bugs. Summarize the most important findings and where they are. Do not edit any files.",
    preset: "code",
    icon: ShieldCheck,
  },
  {
    id: "plan",
    title: "Plan a change",
    description: "Turn an idea into ordered, testable steps before touching files.",
    prompt:
      "Help me plan a small, well-scoped improvement to this project. List the files involved and the steps to verify it.",
    preset: "tasks",
    icon: ListChecks,
  },
  {
    id: "document",
    title: "Write a document",
    description: "Draft a report, README, or spec and export it as DOCX or PDF.",
    prompt:
      "Write a concise project overview document based on the README. Save it as a new file in the workspace.",
    preset: "writing",
    icon: FileText,
  },
];

export function HomePage() {
  const navigate = useNavigate();
  const {
    activeChat,
    isGenerating,
    generatingChatId,
    setActivePreset,
    setDraftPrompt,
    newChat,
    activeModel,
    openPullModal,
  } = useApp();

  if (activeChat) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <div className="mx-auto flex w-full max-w-[820px] shrink-0 items-center justify-between gap-3 px-1 pb-1 pt-1">
          <h1 className="min-w-0 truncate text-[12.5px] font-bold text-ink">
            {activeChat.title}
          </h1>
          <button
            type="button"
            onClick={() => {
              newChat();
              navigate("/");
            }}
            className="flex h-7 shrink-0 items-center gap-1 rounded-full border border-line bg-surface/80 px-3 text-[10.5px] font-bold text-ink-muted transition hover:bg-surface hover:text-ink"
          >
            <Plus size={11} strokeWidth={2.5} />
            New chat
          </button>
        </div>
        <ChatView
          chat={activeChat}
          isGenerating={isGenerating && generatingChatId === activeChat.id}
        />
        <div className="shrink-0 pt-2">
          <div className="mx-auto w-full max-w-[820px] px-1">
            <Composer variant="docked" />
          </div>
        </div>
      </div>
    );
  }

  const useQuickStart = (card: QuickStart) => {
    setActivePreset(card.preset);
    setDraftPrompt(card.prompt);
  };

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto flex min-h-full w-full max-w-[780px] flex-col justify-center px-1 pb-8 pt-2">
        <Hero />

        <div className="mt-7">
          <Composer />
        </div>

        <section className="mt-7" aria-labelledby="quick-start-heading">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 px-1">
            <h2
              id="quick-start-heading"
              className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Quick start
            </h2>
            <span className="text-[10px] font-semibold text-ink-faint">
              Fills the composer — edit it before sending
            </span>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            {QUICK_START.map((card) => {
              const Icon = card.icon;
              return (
                <button
                  key={card.id}
                  type="button"
                  onClick={() => useQuickStart(card)}
                  className="group flex items-start gap-3 rounded-2xl border border-line bg-surface/80 p-3.5 text-left shadow-[0_1px_2px_rgba(96,64,42,0.04)] transition duration-200 hover:-translate-y-0.5 hover:border-peach/70 hover:bg-surface hover:shadow-card"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
                    <Icon size={16} strokeWidth={2.1} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate text-[12.5px] font-bold text-ink">
                        {card.title}
                      </span>
                      <ArrowUpRight
                        size={13}
                        strokeWidth={2.2}
                        className="shrink-0 text-ink-faint opacity-0 transition group-hover:opacity-100"
                      />
                    </span>
                    <span className="mt-0.5 block text-[11px] font-medium leading-relaxed text-ink-muted">
                      {card.description}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        <div className="mt-6">
          <ModelRow />
        </div>

        {!activeModel ? (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-dashed border-line-strong bg-surface/60 px-4 py-3">
            <p className="text-[11.5px] font-semibold text-ink-muted">
              No local model is installed yet. Pull one to start a conversation.
            </p>
            <button
              type="button"
              onClick={openPullModal}
              className="h-8 rounded-full bg-solid px-3.5 text-[11px] font-bold text-solid-ink transition hover:opacity-90"
            >
              Pull a model
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

import { useRef, useState, type FormEvent } from "react";
import { Brain, Plus, Sparkles, Trash2 } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { uid, relativeTime } from "../lib/format";

interface MemoryItem {
  id: string;
  content: string;
  source: string;
  createdAt: number;
}

const SEED_MEMORIES: MemoryItem[] = [
  {
    id: "mem-1",
    content:
      "Prefers concise answers with a concrete example before the theory. Skip the preamble.",
    source: "From chat",
    createdAt: Date.now() - 1000 * 60 * 42,
  },
  {
    id: "mem-2",
    content:
      "Building a Tauri v2 + React desktop client for local Ollama models. Flat, minimal interface with light and dark themes.",
    source: "From chat",
    createdAt: Date.now() - 1000 * 60 * 60 * 5,
  },
  {
    id: "mem-3",
    content:
      "On Apple silicon — prefer arm64 builds and keep memory use low enough for an 8 GB machine.",
    source: "Manual",
    createdAt: Date.now() - 1000 * 60 * 60 * 26,
  },
  {
    id: "mem-4",
    content:
      "No accounts, no telemetry, no cloud sync. Everything should work fully offline.",
    source: "Manual",
    createdAt: Date.now() - 1000 * 60 * 60 * 50,
  },
];

export function MemoryPage() {
  const [memories, setMemories] = useState<MemoryItem[]>(SEED_MEMORIES);
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const addMemory = (event: FormEvent) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content) {
      inputRef.current?.focus();
      return;
    }
    setMemories((current) => [
      { id: uid(), content, source: "Manual", createdAt: Date.now() },
      ...current,
    ]);
    setDraft("");
    inputRef.current?.focus();
  };

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[860px] px-1 pb-6">
        <PageHeader
          title="Memory"
          subtitle="A small local notebook of facts and preferences the assistant can carry between chats. Stored on this device only."
          actions={
            <span className="rounded-full border border-line bg-surface px-3 py-1.5 text-[10px] font-bold text-ink-muted">
              {memories.length} {memories.length === 1 ? "entry" : "entries"}
            </span>
          }
        />

        <form
          onSubmit={addMemory}
          className="mb-3 flex items-center gap-2 rounded-[12px] border border-line bg-surface p-2 transition focus-within:border-ink/30 focus-within:ring-2 focus-within:ring-ink/5"
        >
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-subtle text-ink-muted">
            <Sparkles size={14} strokeWidth={2.1} />
          </span>
          <input
            ref={inputRef}
            type="text"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Add a fact or preference to remember…"
            aria-label="New memory"
            className="h-9 min-w-0 flex-1 bg-transparent px-1 text-[12px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
          />
          <button
            type="submit"
            disabled={!draft.trim()}
            className="flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-solid px-3.5 text-[11px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-35"
          >
            <Plus size={12} strokeWidth={2.6} />
            Save
          </button>
        </form>

        {memories.length === 0 ? (
          <div className="flex flex-col items-center rounded-[12px] border border-line bg-surface px-6 py-14 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-[10px] bg-subtle text-ink-muted">
              <Brain size={22} strokeWidth={1.9} />
            </span>
            <h2 className="mt-4 text-[15px] font-bold text-ink">
              Nothing remembered yet
            </h2>
            <p className="mt-1 max-w-[320px] text-[11.5px] font-medium leading-relaxed text-ink-muted">
              Add a preference above, or let a conversation save something
              useful. You stay in control of every entry.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {memories.map((memory) => (
              <article
                key={memory.id}
                className="group flex items-start gap-3 rounded-[10px] border border-line bg-surface p-3 transition duration-200 hover:border-line-strong hover:bg-subtle"
              >
                <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-[7px] bg-subtle text-ink-muted">
                  <Brain size={15} strokeWidth={2} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12px] font-semibold leading-relaxed text-ink">
                    {memory.content}
                  </p>
                  <div className="mt-1.5 flex items-center gap-2 text-[9px] font-bold text-ink-faint">
                    <span className="rounded-full bg-surface px-1.5 py-0.5 uppercase tracking-[0.06em]">
                      {memory.source}
                    </span>
                    <span>{relativeTime(memory.createdAt)}</span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    setMemories((current) =>
                      current.filter((item) => item.id !== memory.id),
                    )
                  }
                  aria-label="Delete memory"
                  title="Delete memory"
                  className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-ink-faint opacity-0 transition hover:bg-surface hover:text-ink focus-visible:opacity-100 active:scale-95 group-hover:opacity-100"
                >
                  <Trash2 size={13} strokeWidth={2.1} />
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

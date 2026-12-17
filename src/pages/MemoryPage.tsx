import { useRef, useState, type FormEvent } from "react";
import { Brain, Info, Plus, Sparkles, Trash2 } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { useApp } from "../lib/app-context";
import { relativeTime } from "../lib/format";

export function MemoryPage() {
  const { memories, addMemory, deleteMemory } = useApp();
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const saveMemory = (event: FormEvent) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content) {
      inputRef.current?.focus();
      return;
    }
    addMemory(content);
    setDraft("");
    inputRef.current?.focus();
  };

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[900px] px-1 pb-8 pt-1">
        <PageHeader
          title="Memory"
          subtitle="A small local notebook of facts and preferences the assistant carries into new chats. Stored in this browser only."
          actions={
            <span className="rounded-full border border-line bg-surface px-3 py-1.5 text-[10px] font-bold text-ink-muted">
              {memories.length} {memories.length === 1 ? "entry" : "entries"}
            </span>
          }
        />

        <div className="mb-3 flex items-start gap-2.5 rounded-2xl border border-line bg-surface/70 p-3">
          <Info size={14} strokeWidth={2.2} className="mt-0.5 shrink-0 text-peach-deep" />
          <p className="text-[10.5px] font-medium leading-relaxed text-ink-muted">
            Entries you save here are added to the system context of every new
            message, and are never sent anywhere except the local model you are
            chatting with. Remove an entry at any time to stop using it.
          </p>
        </div>

        <form
          onSubmit={saveMemory}
          className="mb-3 flex items-center gap-2 rounded-2xl border border-line bg-surface p-2 shadow-card transition focus-within:border-peach/70 focus-within:ring-4 focus-within:ring-peach/15"
        >
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-peach-soft text-ink">
            <Sparkles size={14} strokeWidth={2.1} />
          </span>
          <input
            ref={inputRef}
            type="text"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Add a fact or preference to remember…"
            aria-label="New memory"
            className="h-9 min-w-0 flex-1 bg-transparent px-1 text-[12.5px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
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
          <div className="flex flex-col items-center rounded-[22px] border border-line bg-surface/80 px-6 py-14 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-peach-soft text-ink">
              <Brain size={22} strokeWidth={1.9} />
            </span>
            <h2 className="mt-4 text-[16px] font-extrabold text-ink">
              Nothing remembered yet
            </h2>
            <p className="mt-1 max-w-[340px] text-[11.5px] font-medium leading-relaxed text-ink-muted">
              Add a preference above — for example how you like answers written,
              or the stack you work with — and it will be included in new chats.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {memories.map((memory) => (
              <article
                key={memory.id}
                className="group flex items-start gap-3 rounded-2xl border border-line bg-surface/85 p-3 transition duration-200 hover:border-peach/60 hover:bg-surface"
              >
                <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
                  <Brain size={15} strokeWidth={2} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] font-semibold leading-relaxed text-ink">
                    {memory.content}
                  </p>
                  <div className="mt-1.5 flex items-center gap-2 text-[9px] font-bold text-ink-faint">
                    <span className="rounded-full bg-subtle px-1.5 py-0.5 uppercase tracking-[0.06em]">
                      {memory.source}
                    </span>
                    <span>{relativeTime(memory.createdAt)}</span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => deleteMemory(memory.id)}
                  aria-label="Delete memory"
                  title="Delete memory"
                  className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-ink-faint opacity-0 transition hover:bg-subtle hover:text-bad focus-visible:opacity-100 active:scale-95 group-hover:opacity-100"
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

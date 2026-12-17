import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  Globe,
  Square,
} from "lucide-react";
import { useApp } from "../lib/app-context";
import { getPreset } from "../lib/presets";
import { cn, formatBytes } from "../lib/format";
import { PresetTabs } from "./PresetTabs";

function ModelSelector({ placement }: { placement: "bottom" | "top" }) {
  const {
    models,
    activeModel,
    setActiveModelName,
    modelsLoading,
    status,
    openPullModal,
  } = useApp();
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const index = models.findIndex((model) => model.name === activeModel?.name);
    setActiveIndex(index >= 0 ? index : 0);
    const frame = window.requestAnimationFrame(() => listRef.current?.focus());
    return () => window.cancelAnimationFrame(frame);
  }, [open, models, activeModel]);

  useEffect(() => {
    if (!open) return;
    const handlePointer = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handlePointer);
    return () => document.removeEventListener("mousedown", handlePointer);
  }, [open]);

  const close = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };

  const select = (name: string) => {
    setActiveModelName(name);
    close();
  };

  const onListKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!models.length) return;
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        setActiveIndex((index) => (index + 1) % models.length);
        break;
      case "ArrowUp":
        event.preventDefault();
        setActiveIndex((index) => (index - 1 + models.length) % models.length);
        break;
      case "Home":
        event.preventDefault();
        setActiveIndex(0);
        break;
      case "End":
        event.preventDefault();
        setActiveIndex(models.length - 1);
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        select(models[activeIndex].name);
        break;
      case "Escape":
        event.preventDefault();
        close();
        break;
      case "Tab":
        setOpen(false);
        break;
      default:
        break;
    }
  };

  const running = Boolean(status?.running);

  return (
    <div className="relative min-w-0 shrink-0" ref={containerRef}>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
          }
        }}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Active model: ${activeModel?.name ?? "none"}. Change model`}
        title={status?.baseUrl ? `Ollama · ${status.baseUrl}` : "Choose model"}
        className={cn(
          "flex h-8 min-w-0 max-w-[190px] items-center gap-1.5 rounded-full border border-line bg-canvas/70 px-2.5 text-ink-soft transition duration-200 hover:bg-subtle hover:text-ink",
          open && "border-line-strong bg-subtle text-ink",
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            "h-1.5 w-1.5 shrink-0 rounded-full",
            !status ? "bg-warn" : running ? "bg-good" : "bg-bad",
          )}
        />
        <span className="truncate text-[11px] font-bold">
          {activeModel?.name ?? (modelsLoading ? "Loading models…" : "Select model")}
        </span>
        <ChevronDown
          size={12}
          strokeWidth={2.6}
          className={cn(
            "shrink-0 text-ink-faint transition-transform duration-200",
            open && "rotate-180",
          )}
        />
      </button>

      {open ? (
        <div
          className={cn(
            "absolute right-0 z-40 w-[290px] rounded-2xl border border-line bg-surface p-1.5 shadow-pop animate-fade-in-fast",
            placement === "top" ? "bottom-full mb-2" : "top-full mt-2",
          )}
        >
          <p className="px-2 pb-1 pt-1 text-[9.5px] font-bold uppercase tracking-[0.14em] text-ink-faint">
            Installed models
          </p>
          {modelsLoading ? (
            <div className="px-2 py-3 text-[11.5px] font-semibold text-ink-muted">
              Reading local models…
            </div>
          ) : models.length === 0 ? (
            <div className="px-2 py-3 text-[11.5px] font-semibold text-ink-muted">
              No models installed yet.
            </div>
          ) : (
            <div
              ref={listRef}
              role="listbox"
              tabIndex={-1}
              aria-label="Installed models"
              aria-activedescendant={`model-option-${activeIndex}`}
              onKeyDown={onListKeyDown}
              className="max-h-[228px] overflow-y-auto outline-none"
            >
              {models.map((model, index) => {
                const selected = model.name === activeModel?.name;
                return (
                  <div
                    key={model.name}
                    id={`model-option-${index}`}
                    role="option"
                    aria-selected={selected}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => select(model.name)}
                    className={cn(
                      "flex cursor-pointer items-center gap-2 rounded-lg px-2 py-[7px] text-[11.5px] font-bold transition",
                      index === activeIndex
                        ? "bg-subtle text-ink"
                        : "text-ink-muted",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{model.name}</span>
                    <span className="shrink-0 text-[9.5px] font-semibold text-ink-faint">
                      {formatBytes(model.sizeBytes)}
                    </span>
                    {selected ? (
                      <Check size={12} strokeWidth={3} className="shrink-0 text-peach-deep" />
                    ) : (
                      <span className="w-3 shrink-0" />
                    )}
                  </div>
                );
              })}
            </div>
          )}
          <div className="mt-1 border-t border-line pt-1">
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                openPullModal();
              }}
              className="flex h-8 w-full items-center justify-center rounded-lg text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink"
            >
              Pull another model…
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function Composer({
  variant = "hero",
}: {
  variant?: "hero" | "docked";
}) {
  const {
    activeModel,
    activeChat,
    activePreset,
    isGenerating,
    sendMessage,
    stopGeneration,
    webSearchEnabled,
    setWebSearchEnabled,
    draftPrompt,
    setDraftPrompt,
    openPullModal,
  } = useApp();

  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const preset = getPreset(activePreset);

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "0px";
    element.style.height = `${Math.min(element.scrollHeight, variant === "hero" ? 180 : 140)}px`;
  }, [text, variant]);

  // Quick-start cards on the Home page place a prompt here.
  useEffect(() => {
    if (!draftPrompt) return;
    setText(draftPrompt);
    setDraftPrompt("");
    const frame = window.requestAnimationFrame(() => {
      const element = textareaRef.current;
      element?.focus();
      if (element) {
        element.setSelectionRange(element.value.length, element.value.length);
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [draftPrompt, setDraftPrompt]);

  // Switching chats clears any half-written prompt for the previous one.
  const chatKey = activeChat?.id ?? "new";
  const previousChatKey = useRef(chatKey);
  useEffect(() => {
    if (previousChatKey.current !== chatKey) {
      previousChatKey.current = chatKey;
      if (!isGenerating) setText("");
    }
  }, [chatKey, isGenerating]);

  const submit = () => {
    if (isGenerating) {
      stopGeneration();
      return;
    }
    const value = text.trim();
    if (!value || !activeModel) return;
    setText("");
    void sendMessage(value);
  };

  const onTextKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      className={cn(
        "rounded-[22px] border border-line bg-surface transition duration-200 focus-within:border-peach/70 focus-within:shadow-[0_0_0_4px_rgb(var(--peach)/0.14),var(--shadow-card)]",
        "shadow-card",
        variant === "docked" ? "p-2" : "p-2.5",
      )}
      aria-label="Message composer"
    >
      <textarea
        ref={textareaRef}
        rows={1}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onTextKeyDown}
        placeholder={
          activeModel
            ? preset.placeholder
            : "Select or pull a model to start chatting…"
        }
        aria-label="Message"
        disabled={!activeModel && !isGenerating}
        className={cn(
          "w-full resize-none bg-transparent outline-none placeholder:font-medium placeholder:text-ink-faint disabled:cursor-not-allowed",
          variant === "hero"
            ? "max-h-[180px] min-h-[70px] px-3.5 pb-1 pt-3 text-[15px] font-medium leading-[1.6] text-ink"
            : "max-h-[140px] min-h-[38px] px-2.5 pb-1 pt-1.5 text-[13.5px] font-medium leading-[1.55] text-ink",
        )}
      />

      {/* Footer: presets, web search, model, send */}
      <div className="flex items-center gap-1.5 px-1 pt-1.5">
        <PresetTabs className="min-w-0 flex-1" />
        <button
          type="button"
          onClick={() => setWebSearchEnabled(!webSearchEnabled)}
          aria-pressed={webSearchEnabled}
          title={
            webSearchEnabled
              ? "Web search is on — Firecrawl results are added before each reply"
              : "Add live web results (needs a Firecrawl key in Settings)"
          }
          className={cn(
            "flex h-7 shrink-0 items-center gap-1.5 rounded-full border px-2.5 text-[10.5px] font-bold transition duration-200 active:scale-[0.97]",
            webSearchEnabled
              ? "border-peach/60 bg-peach-soft text-ink"
              : "border-line bg-canvas/60 text-ink-muted hover:bg-subtle hover:text-ink",
          )}
        >
          <Globe size={12} strokeWidth={2.2} />
          <span className="hidden sm:inline">Web</span>
        </button>
        <ModelSelector placement={variant === "docked" ? "top" : "bottom"} />
        <button
          type="submit"
          aria-label={isGenerating ? "Stop generating" : "Send message"}
          title={isGenerating ? "Stop generating" : "Send message"}
          disabled={!isGenerating && (!text.trim() || !activeModel)}
          className={cn(
            "grid h-9 w-9 shrink-0 place-items-center rounded-full transition duration-200 active:scale-95",
            isGenerating
              ? "bg-bad text-white hover:brightness-105"
              : "bg-solid text-solid-ink hover:opacity-90 disabled:pointer-events-none disabled:opacity-30",
          )}
        >
          {isGenerating ? (
            <Square size={11} fill="currentColor" strokeWidth={0} />
          ) : (
            <ArrowUp size={17} strokeWidth={2.7} />
          )}
        </button>
      </div>

      {!activeModel ? (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-line-strong px-3 py-2">
          <p className="text-[10.5px] font-semibold text-ink-muted">
            No model selected. Pull a model or pick one from the Models page to start chatting.
          </p>
          <button
            type="button"
            onClick={openPullModal}
            className="h-7 shrink-0 rounded-full bg-solid px-3 text-[10.5px] font-bold text-solid-ink transition hover:opacity-90"
          >
            Pull a model
          </button>
        </div>
      ) : null}
    </form>
  );
}

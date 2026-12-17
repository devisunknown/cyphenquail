import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
} from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  Globe,
  Image as ImageIcon,
  Link2,
  Mic,
  Paperclip,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { useApp } from "../lib/app-context";
import { getPreset } from "../lib/presets";
import { cn, formatBytes } from "../lib/format";

type ChipKey = "deepResearch" | "image" | "search" | "sources";

interface Attachment {
  id: string;
  name: string;
}

function ModelSelector({ placement }: { placement: "bottom" | "top" }) {
  const { models, activeModel, setActiveModelName, modelsLoading } = useApp();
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

  return (
    <div className="relative min-w-0" ref={containerRef}>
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
        className={cn(
          "flex h-8 min-w-0 items-center gap-1.5 rounded-pill border border-line bg-surface px-2.5 text-ink-soft transition duration-200 hover:bg-subtle hover:text-ink",
          open && "border-line-strong bg-subtle text-ink",
        )}
      >
        <span className="grid h-[18px] w-[18px] shrink-0 place-items-center rounded-[5px] bg-subtle text-ink-muted">
          <Sparkles size={11} strokeWidth={2.4} />
        </span>
        <span className="truncate text-[11.5px] font-bold">
          {activeModel?.name ?? (modelsLoading ? "Loading models…" : "Select model")}
        </span>
        {activeModel ? (
          <span className="hidden text-[10px] font-semibold text-ink-faint sm:inline">
            {formatBytes(activeModel.sizeBytes)}
          </span>
        ) : null}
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
            "absolute left-0 z-40 w-[286px] rounded-[12px] border border-line bg-surface p-1.5 shadow-pop animate-fade-in-fast",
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
                      "flex cursor-pointer items-center gap-2 rounded-[7px] px-2 py-[7px] text-[11.5px] font-bold transition",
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
                      <Check
                        size={12}
                        strokeWidth={3}
                        className="shrink-0 text-ink"
                      />
                    ) : (
                      <span className="w-3 shrink-0" />
                    )}
                  </div>
                );
              })}
            </div>
          )}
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
    activePreset,
    isGenerating,
    status,
    sendMessage,
    stopGeneration,
  } = useApp();

  const [text, setText] = useState("");
  const [chips, setChips] = useState<Record<ChipKey, boolean>>({
    deepResearch: false,
    image: false,
    search: false,
    sources: false,
  });
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [listening, setListening] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const preset = getPreset(activePreset);
  const running = Boolean(status?.running);
  const checking = !status;

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "0px";
    element.style.height = `${Math.min(element.scrollHeight, 120)}px`;
  }, [text]);

  useEffect(() => {
    if (!listening) return;
    const timer = window.setTimeout(() => setListening(false), 2400);
    return () => window.clearTimeout(timer);
  }, [listening]);

  const toggleChip = (key: ChipKey) => {
    setChips((current) => ({ ...current, [key]: !current[key] }));
  };

  const addFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    if (files.length) {
      setAttachments((current) => [
        ...current,
        ...files.slice(0, 3 - current.length).map((file) => ({
          id: `${file.name}-${file.size}-${Math.random().toString(36).slice(2, 6)}`,
          name: file.name,
        })),
      ]);
    }
    event.target.value = "";
  };

  const submit = () => {
    if (isGenerating) {
      stopGeneration();
      return;
    }
    const value = text.trim();
    if (!value) return;
    setText("");
    setAttachments([]);
    setListening(false);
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

  const chipBase =
    "inline-flex h-[26px] items-center gap-1.5 rounded-pill border px-2.5 text-[10.5px] font-bold transition duration-200 active:scale-[0.97]";
  const chipOff =
    "border-line bg-surface text-ink-muted hover:bg-subtle hover:text-ink";
  const chipOn = "border-transparent bg-solid text-solid-ink";

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      className={cn(
        "rounded-[16px] border border-line bg-surface p-2.5",
        variant === "docked" && "border-line-strong",
      )}
      aria-label="Message composer"
    >
      {/* Model + connection row */}
      <div className="flex items-center justify-between gap-2 px-1 pb-2">
        <ModelSelector placement={variant === "docked" ? "top" : "bottom"} />

        <div
          className="flex shrink-0 items-center gap-1.5 text-[10.5px] font-bold text-ink-muted"
          title={status?.baseUrl}
        >
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              checking ? "bg-warn" : running ? "bg-good" : "bg-bad",
            )}
            aria-hidden="true"
          />
          <span className="hidden sm:inline">Local · Ollama</span>
          <span className="sm:hidden">{running ? "Local" : "Offline"}</span>
        </div>
      </div>

      {/* Input surface */}
      <div className="rounded-[12px] border border-line bg-canvas p-1.5 transition focus-within:border-ink/30 focus-within:ring-2 focus-within:ring-ink/5">
        <div className="flex items-end gap-1">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            aria-label="Attach files"
            title="Attach files"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
          >
            <Paperclip size={16} strokeWidth={2.1} />
          </button>
          <input
            ref={fileRef}
            type="file"
            multiple
            className="hidden"
            onChange={addFiles}
            aria-hidden="true"
            tabIndex={-1}
          />

          <textarea
            ref={textareaRef}
            rows={1}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={onTextKeyDown}
            placeholder={listening ? "Listening…" : preset.placeholder}
            aria-label="Message"
            className="max-h-[120px] min-h-[36px] flex-1 resize-none bg-transparent px-1 py-[7px] text-[13px] font-semibold leading-[1.5] text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
          />

          <button
            type="button"
            onClick={() => setListening((value) => !value)}
            aria-label={listening ? "Stop voice input" : "Start voice input"}
            aria-pressed={listening}
            title="Voice input"
            className={cn(
              "grid h-9 w-9 shrink-0 place-items-center rounded-full transition active:scale-95",
              listening
                ? "bg-bad text-white"
                : "text-ink-muted hover:bg-subtle hover:text-ink",
            )}
          >
            <Mic
              size={16}
              strokeWidth={2.1}
              className={cn(listening && "animate-soft-pulse")}
            />
          </button>

          <button
            type="submit"
            aria-label={isGenerating ? "Stop generating" : "Send message"}
            title={isGenerating ? "Stop generating" : "Send message"}
            disabled={!isGenerating && !text.trim()}
            className={cn(
              "grid h-9 w-9 shrink-0 place-items-center rounded-full transition duration-200 active:scale-95",
              isGenerating
                ? "bg-bad text-white hover:brightness-105"
                : "bg-solid text-solid-ink hover:opacity-90 disabled:pointer-events-none disabled:opacity-35",
            )}
          >
            {isGenerating ? (
              <Square size={11} fill="currentColor" strokeWidth={0} />
            ) : (
              <ArrowUp size={17} strokeWidth={2.7} />
            )}
          </button>
        </div>

        {attachments.length ? (
          <div className="flex flex-wrap gap-1.5 px-1.5 pb-1.5 pt-1">
            {attachments.map((file) => (
              <span
                key={file.id}
                className="inline-flex max-w-[180px] items-center gap-1 rounded-pill border border-line bg-subtle px-2 py-1 text-[10px] font-semibold text-ink-soft"
              >
                <Paperclip size={10} strokeWidth={2.2} className="shrink-0" />
                <span className="truncate">{file.name}</span>
                <button
                  type="button"
                  aria-label={`Remove ${file.name}`}
                  onClick={() =>
                    setAttachments((current) =>
                      current.filter((entry) => entry.id !== file.id),
                    )
                  }
                  className="grid h-3.5 w-3.5 shrink-0 place-items-center rounded-full transition hover:bg-ink/10"
                >
                  <X size={9} strokeWidth={3} />
                </button>
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {/* Tool chips */}
      <div className="flex flex-wrap items-center gap-1.5 px-1 pt-2">
        <button
          type="button"
          onClick={() => toggleChip("deepResearch")}
          aria-pressed={chips.deepResearch}
          className={cn(chipBase, chips.deepResearch ? chipOn : chipOff)}
        >
          <Sparkles size={12} strokeWidth={2.3} />
          Deep Research
        </button>
        <button
          type="button"
          onClick={() => toggleChip("image")}
          aria-pressed={chips.image}
          className={cn(chipBase, chips.image ? chipOn : chipOff)}
        >
          <ImageIcon size={12} strokeWidth={2.2} />
          Make an Image
        </button>
        <button
          type="button"
          onClick={() => toggleChip("search")}
          aria-pressed={chips.search}
          className={cn(chipBase, chips.search ? chipOn : chipOff)}
        >
          <Globe size={12} strokeWidth={2.2} />
          Search
        </button>
        <button
          type="button"
          onClick={() => toggleChip("sources")}
          aria-pressed={chips.sources}
          aria-label="Toggle sources"
          title="Sources"
          className={cn(chipBase, "w-[30px] justify-center px-0", chips.sources ? chipOn : chipOff)}
        >
          <Link2 size={12} strokeWidth={2.3} />
        </button>

        <span className="ml-auto hidden items-center gap-1 pr-1 text-[9.5px] font-semibold text-ink-faint sm:flex">
          <kbd className="rounded-[4px] border border-line bg-subtle px-1 py-px text-[9px] font-bold text-ink-muted">
            Enter
          </kbd>
          to send
        </span>
      </div>

      {!activeModel && !isGenerating ? (
        <p className="px-2 pt-2 text-[10px] font-semibold text-bad">
          No model selected — pull one below to start chatting.
        </p>
      ) : null}
    </form>
  );
}

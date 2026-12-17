import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import {
  CheckCircle2,
  Download,
  Loader2,
  Plus,
  X,
} from "lucide-react";
import { useApp } from "../lib/app-context";
import { formatBytes } from "../lib/format";

const SUGGESTIONS = ["llama3.2:1b", "qwen3:8b", "gemma3:1b"];

export function PullModelModal() {
  const {
    pullModalOpen,
    closePullModal,
    openPullModal,
    pull,
    startPull,
    cancelPull,
    dismissPull,
  } = useApp();
  const [name, setName] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!pullModalOpen) return;
    previouslyFocused.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    // A finished or failed pull is cleared when the dialog is reopened; an
    // active pull keeps running and is shown again.
    if (pull && pull.phase !== "pulling") dismissPull();
    if (!pull || pull.phase !== "pulling") setName("");
    const frame = window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => {
      window.cancelAnimationFrame(frame);
      previouslyFocused.current?.focus();
      previouslyFocused.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pullModalOpen]);

  if (!pullModalOpen) return null;

  const pulling = pull?.phase === "pulling";
  const done = pull?.phase === "done";
  const error = pull?.phase === "error" ? pull.error : "";
  const progress = pull?.progress ?? null;
  const percent = progress?.percent ?? 0;

  const close = () => {
    // Closing hides the dialog only; a running pull continues in the
    // background and can be reopened from Settings, Models, or the composer.
    closePullModal();
  };

  const start = () => {
    if (pulling) return;
    const trimmed = name.trim();
    if (!trimmed) {
      inputRef.current?.focus();
      return;
    }
    void startPull(trimmed);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      close();
      return;
    }
    if (event.key !== "Tab") return;

    const focusable = Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
      ) ?? [],
    ).filter((element) => element.offsetParent !== null);

    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];

    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-[#2a2119]/40 p-6 animate-fade-in-fast"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="pull-model-title"
        aria-describedby="pull-model-description"
        onKeyDown={onKeyDown}
        className="relative w-full max-w-[440px] rounded-[22px] border border-line bg-surface p-5 shadow-pop animate-fade-in"
      >
        <div className="flex items-start gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
            <Download size={18} strokeWidth={2.2} />
          </span>
          <div className="min-w-0 flex-1">
            <h2
              id="pull-model-title"
              className="text-[17px] font-extrabold leading-tight text-ink"
            >
              Pull a model
            </h2>
            <p
              id="pull-model-description"
              className="mt-1 text-[11.5px] font-medium leading-relaxed text-ink-muted"
            >
              Downloads from the Ollama library straight to this machine. Close
              this dialog any time — the download keeps going in the background.
            </p>
          </div>
          <button
            type="button"
            onClick={close}
            aria-label="Close pull model dialog"
            className="grid h-8 w-8 shrink-0 place-items-center rounded-full text-ink-faint transition hover:bg-subtle hover:text-ink active:scale-95"
          >
            <X size={15} strokeWidth={2.4} />
          </button>
        </div>

        <label
          htmlFor="pull-model-name"
          className="mt-4 block text-[10px] font-bold uppercase tracking-[0.12em] text-ink-faint"
        >
          Model name
        </label>
        <div className="mt-1.5 flex items-center gap-2">
          <input
            ref={inputRef}
            id="pull-model-name"
            type="text"
            value={pulling || done ? (pull?.name ?? "") : name}
            onChange={(event) => setName(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                start();
              }
            }}
            placeholder="e.g. llama3.2:3b"
            disabled={pulling || done}
            className="h-10 min-w-0 flex-1 rounded-xl border border-line bg-canvas px-3 text-[12.5px] font-semibold text-ink outline-none transition placeholder:font-medium placeholder:text-ink-faint focus:border-peach/70 focus-visible:ring-2 focus-visible:ring-peach/25 disabled:opacity-60"
          />
          <button
            type="button"
            onClick={start}
            disabled={pulling || done || !name.trim()}
            className="flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-solid px-3.5 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-45"
          >
            {pulling ? (
              <Loader2 size={13} className="animate-spin" />
            ) : done ? (
              <CheckCircle2 size={13} />
            ) : (
              <Plus size={13} strokeWidth={2.6} />
            )}
            {pulling ? "Pulling…" : done ? "Added" : "Pull"}
          </button>
        </div>

        {!pulling && !done ? (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <span className="text-[9.5px] font-semibold text-ink-faint">
              Try:
            </span>
            {SUGGESTIONS.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => setName(suggestion)}
                className="rounded-full border border-line bg-surface px-2 py-1 text-[9.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink"
              >
                {suggestion}
              </button>
            ))}
          </div>
        ) : null}

        {pulling || done ? (
          <div className="mt-4" aria-live="polite" aria-busy={pulling}>
            <div className="flex items-center justify-between gap-2 text-[10.5px] font-bold text-ink-muted">
              <span className="flex min-w-0 items-center gap-1.5">
                {pulling ? (
                  <Loader2 size={11} className="shrink-0 animate-spin" />
                ) : (
                  <CheckCircle2 size={12} className="shrink-0 text-good" />
                )}
                <span className="truncate">
                  {done
                    ? "Model added — ready to chat"
                    : (progress?.status ?? "Preparing download")}
                </span>
              </span>
              <span className="shrink-0 tabular-nums">{Math.round(percent)}%</span>
            </div>

            <div
              className="mt-2 h-2 overflow-hidden rounded-full border border-line bg-subtle"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(percent)}
              aria-label="Model download progress"
            >
              <div
                className="h-full rounded-full bg-gradient-to-r from-peach to-peach-deep transition-[width] duration-200 ease-smooth"
                style={{ width: `${Math.max(percent, 2)}%` }}
              />
            </div>

            <div className="mt-1.5 flex justify-between gap-2 text-[9.5px] font-semibold text-ink-faint">
              <span>
                {progress && progress.totalBytes > 0
                  ? `${formatBytes(progress.completedBytes)} of ${formatBytes(progress.totalBytes)}`
                  : "Contacting registry…"}
              </span>
              <span>{pulling ? "Keeps running if you close this" : "Done"}</span>
            </div>
          </div>
        ) : null}

        {error ? (
          <p className="mt-2 text-[11px] font-semibold text-bad" role="alert">
            {error}
          </p>
        ) : null}

        <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
          {pulling ? (
            <>
              <button
                type="button"
                onClick={close}
                className="h-9 rounded-full border border-line bg-surface px-4 text-[11.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink"
              >
                Run in background
              </button>
              <button
                type="button"
                onClick={cancelPull}
                className="h-9 rounded-full border border-bad/25 bg-bad/10 px-4 text-[11.5px] font-bold text-bad transition hover:bg-bad/15 active:scale-[0.98]"
              >
                Cancel pull
              </button>
            </>
          ) : done ? (
            <button
              type="button"
              onClick={() => {
                dismissPull();
                closePullModal();
              }}
              className="h-9 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
            >
              Done
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  dismissPull();
                  close();
                }}
                className="h-9 rounded-full border border-line bg-surface px-4 text-[11.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink"
              >
                Close
              </button>
              {error ? (
                <button
                  type="button"
                  onClick={() => {
                    dismissPull();
                    openPullModal();
                  }}
                  className="h-9 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90"
                >
                  Try again
                </button>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

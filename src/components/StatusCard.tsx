import { Cpu, Download, RotateCw } from "lucide-react";
import { useApp } from "../lib/app-context";
import { OLLAMA_DOWNLOAD_URL } from "../lib/constants";
import { cn } from "../lib/format";

export function StatusCard({ collapsed }: { collapsed: boolean }) {
  const { status, statusLoading, activeModel, refreshStatus } = useApp();
  const checking = statusLoading || !status;
  const running = Boolean(status?.running);
  const modelName = activeModel?.name ?? "No model selected";

  const dot = checking ? (
    <span className="relative flex h-2 w-2" aria-hidden="true">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-warn/60" />
      <span className="relative inline-flex h-2 w-2 rounded-full bg-warn" />
    </span>
  ) : running ? (
    <span className="relative flex h-2 w-2" aria-hidden="true">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-good/50" />
      <span className="relative inline-flex h-2 w-2 rounded-full bg-good" />
    </span>
  ) : (
    <span className="relative flex h-2 w-2" aria-hidden="true">
      <span className="relative inline-flex h-2 w-2 rounded-full bg-bad" />
    </span>
  );

  const statusLabel = checking
    ? "Checking Ollama…"
    : running
      ? "Ollama running"
      : "Ollama not running";

  if (collapsed) {
    return (
      <div
        className="flex flex-col items-center gap-1.5 rounded-xl border border-line bg-surface px-1.5 py-2.5"
        title={`${statusLabel} · ${modelName}`}
      >
        {dot}
        <span className="w-full truncate text-center text-[9px] font-bold uppercase tracking-wide text-ink-muted">
          {activeModel ? activeModel.name.split(":")[0] : "Ollama"}
        </span>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-2.5 shadow-[0_1px_2px_rgba(96,64,42,0.04)] dark:shadow-none">
      <div className="flex items-center gap-1.5">
        {dot}
        <span className="min-w-0 flex-1 truncate text-[11px] font-bold text-ink">
          {statusLabel}
        </span>
        <button
          type="button"
          onClick={() => void refreshStatus()}
          aria-label="Check Ollama status"
          title="Check Ollama status"
          className="grid h-6 w-6 shrink-0 place-items-center rounded-full text-ink-faint transition hover:bg-subtle hover:text-ink active:scale-95"
        >
          <RotateCw
            size={11}
            strokeWidth={2.4}
            className={cn(statusLoading && "animate-spin")}
          />
        </button>
      </div>

      <div
        className="mt-1 flex items-center gap-1 text-[10.5px] font-semibold text-ink-muted"
        title={status?.baseUrl}
      >
        <Cpu size={11} strokeWidth={2.2} className="shrink-0 opacity-70" />
        <span className="truncate">{modelName}</span>
      </div>

      {!checking && !running ? (
        <a
          href={OLLAMA_DOWNLOAD_URL}
          target="_blank"
          rel="noreferrer"
          className="mt-2 flex h-8 w-full items-center justify-center gap-1.5 rounded-full bg-solid text-[10.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
        >
          <Download size={12} strokeWidth={2.4} />
          Open download page
        </a>
      ) : null}
    </div>
  );
}

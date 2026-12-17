import { Boxes, Check, Cpu, Download, Loader2 } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { useApp } from "../lib/app-context";
import { cn, formatBytes, relativeTime } from "../lib/format";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[8px] border border-line bg-subtle px-2.5 py-2">
      <p className="text-[8.5px] font-bold uppercase tracking-[0.12em] text-ink-faint">
        {label}
      </p>
      <p className="mt-0.5 truncate text-[11px] font-bold text-ink">{value}</p>
    </div>
  );
}

export function ModelsPage() {
  const {
    models,
    modelsLoading,
    activeModel,
    setActiveModelName,
    openPullModal,
    status,
    refreshStatus,
    statusLoading,
  } = useApp();

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[900px] px-1 pb-6">
        <PageHeader
          title="Models"
          subtitle="Models are stored on this machine and served by Ollama at 127.0.0.1. Nothing is downloaded unless you ask."
          actions={
            <button
              type="button"
              onClick={openPullModal}
              className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
            >
              <Download size={13} strokeWidth={2.4} />
              Pull model
            </button>
          }
        />

        <div className="mb-3 flex items-center gap-2 rounded-[8px] border border-line bg-subtle px-3 py-2 text-[10.5px] font-semibold text-ink-muted">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              !status ? "bg-warn" : status.running ? "bg-good" : "bg-bad",
            )}
          />
          <span className="min-w-0 flex-1 truncate">
            {!status
              ? "Checking Ollama…"
              : status.running
                ? `Ollama ${status.version ?? ""} running · ${formatBytes(
                    models.reduce((total, model) => total + model.sizeBytes, 0),
                  )} on disk`
                : "Ollama is not reachable — start it to use these models"}
          </span>
          <button
            type="button"
            onClick={() => void refreshStatus()}
            aria-label="Refresh Ollama status"
            className="grid h-5 w-5 place-items-center rounded-full transition hover:bg-surface hover:text-ink"
          >
            <Loader2
              size={11}
              strokeWidth={2.4}
              className={cn(statusLoading && "animate-spin")}
            />
          </button>
        </div>

        {activeModel ? (
          <section className="mb-4 rounded-[12px] border border-line bg-surface p-4">
            <div className="flex items-start gap-3.5">
              <span className="grid h-12 w-12 shrink-0 place-items-center rounded-[10px] bg-subtle text-ink-muted">
                <Boxes size={22} strokeWidth={1.9} />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="truncate text-[17px] font-bold leading-tight tracking-tight text-ink">
                    {activeModel.name}
                  </h2>
                  <span className="rounded-full bg-subtle px-2 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.1em] text-ink-muted">
                    Active
                  </span>
                </div>
                <p className="mt-1 text-[11px] font-semibold text-ink-muted">
                  {activeModel.family} · {activeModel.parameterSize} parameters ·{" "}
                  {activeModel.quantization}
                </p>
                <div className="mt-3 grid grid-cols-3 gap-2">
                  <Stat label="Size" value={formatBytes(activeModel.sizeBytes)} />
                  <Stat label="Runtime" value="Ollama" />
                  <Stat
                    label="Modified"
                    value={relativeTime(new Date(activeModel.modifiedAt).getTime())}
                  />
                </div>
              </div>
            </div>
          </section>
        ) : null}

        <div className="mb-2 flex items-baseline justify-between px-1">
          <h2 className="text-[12px] font-bold text-ink">
            All installed
          </h2>
          <span className="text-[10px] font-bold text-ink-faint">
            {models.length} {models.length === 1 ? "model" : "models"}
          </span>
        </div>

        {modelsLoading ? (
          <div className="grid gap-2.5 md:grid-cols-2">
            {Array.from({ length: 4 }).map((_, index) => (
              <div
                key={index}
                className="h-[70px] animate-pulse rounded-[10px] border border-line bg-subtle"
              />
            ))}
          </div>
        ) : models.length === 0 ? (
          <div className="flex flex-col items-center rounded-[12px] border border-line bg-surface px-6 py-12 text-center">
            <Cpu size={24} strokeWidth={1.8} className="text-ink-faint" />
            <h3 className="mt-3 text-[14px] font-bold text-ink">
              No models installed
            </h3>
            <p className="mt-1 max-w-[300px] text-[11px] font-medium leading-relaxed text-ink-muted">
              Pull a small model to get started — <code>llama3.2:1b</code> is a
              good first download.
            </p>
            <button
              type="button"
              onClick={openPullModal}
              className="mt-4 flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink"
            >
              <Download size={13} />
              Pull model
            </button>
          </div>
        ) : (
          <div className="grid gap-2.5 md:grid-cols-2">
            {models.map((model) => {
              const active = model.name === activeModel?.name;
              return (
                <div
                  key={model.name}
                  className={cn(
                    "flex items-center gap-3 rounded-[10px] border p-3 transition duration-200",
                    active
                      ? "border-ink/40 bg-subtle"
                      : "border-line bg-surface hover:border-line-strong hover:bg-subtle",
                  )}
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-[7px] bg-subtle text-ink-muted">
                    <Cpu size={15} strokeWidth={2.1} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <p className="truncate text-[12px] font-bold text-ink">
                        {model.name}
                      </p>
                      {active ? (
                        <Check
                          size={12}
                          strokeWidth={3}
                          className="shrink-0 text-ink"
                          aria-label="Active model"
                        />
                      ) : null}
                    </div>
                    <p className="mt-0.5 truncate text-[9.5px] font-semibold text-ink-faint">
                      {model.family} · {model.parameterSize} ·{" "}
                      {formatBytes(model.sizeBytes)}
                    </p>
                  </div>
                  {active ? (
                    <span className="shrink-0 rounded-full bg-surface px-2 py-1 text-[8.5px] font-bold uppercase tracking-[0.08em] text-ink-muted">
                      In use
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setActiveModelName(model.name)}
                      className="shrink-0 rounded-full border border-line bg-surface px-2.5 py-1 text-[9.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
                    >
                      Use
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

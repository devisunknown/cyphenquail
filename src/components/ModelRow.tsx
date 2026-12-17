import { useNavigate } from "react-router";
import { Check, Cpu, Plus } from "lucide-react";
import { useApp } from "../lib/app-context";
import { cn, formatBytes } from "../lib/format";

export function ModelRow() {
  const { models, activeModel, setActiveModelName, modelsLoading, openPullModal } =
    useApp();
  const navigate = useNavigate();

  return (
    <section aria-labelledby="installed-models-heading">
      <div className="mb-2 flex items-baseline justify-between gap-3 px-1">
        <h2
          id="installed-models-heading"
          className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
        >
          Models on this machine
        </h2>
        <button
          type="button"
          onClick={() => navigate("/models")}
          className="rounded-full px-1 text-[10.5px] font-bold text-ink-faint transition hover:text-ink"
        >
          View all
        </button>
      </div>

      <div className="flex gap-2 overflow-x-auto no-scrollbar pb-0.5">
        {modelsLoading
          ? Array.from({ length: 5 }).map((_, index) => (
              <div
                key={index}
                className="h-[74px] w-[136px] shrink-0 animate-pulse rounded-2xl border border-line bg-surface/60"
                aria-hidden="true"
              />
            ))
          : models.map((model) => {
              const active = model.name === activeModel?.name;
              return (
                <button
                  key={model.name}
                  type="button"
                  onClick={() => setActiveModelName(model.name)}
                  aria-pressed={active}
                  title={`${model.name} — ${formatBytes(model.sizeBytes)}`}
                  className={cn(
                    "group relative flex h-[74px] w-[136px] shrink-0 flex-col justify-center gap-1 rounded-2xl border px-3 text-left transition duration-200",
                    active
                      ? "border-peach/70 bg-surface shadow-card"
                      : "border-line bg-surface/70 hover:border-line-strong hover:bg-surface",
                  )}
                >
                  <span className="flex min-w-0 items-center gap-1.5">
                    <span
                      className={cn(
                        "grid h-[20px] w-[20px] shrink-0 place-items-center rounded-md",
                        active ? "bg-peach-soft text-ink" : "bg-subtle text-ink-muted",
                      )}
                    >
                      <Cpu size={11} strokeWidth={2.2} />
                    </span>
                    <span className="truncate text-[11.5px] font-bold text-ink">
                      {model.name}
                    </span>
                  </span>
                  <span className="truncate pl-[26px] text-[9.5px] font-semibold text-ink-faint">
                    {formatBytes(model.sizeBytes)} · {model.parameterSize}
                  </span>
                  {active ? (
                    <span className="absolute right-2 top-2 grid h-[15px] w-[15px] place-items-center rounded-full bg-solid text-solid-ink">
                      <Check size={8} strokeWidth={3.4} />
                    </span>
                  ) : null}
                </button>
              );
            })}

        <button
          type="button"
          onClick={openPullModal}
          className="flex h-[74px] w-[136px] shrink-0 items-center justify-center gap-2 rounded-2xl border border-dashed border-line-strong bg-transparent text-ink-muted transition duration-200 hover:border-peach-deep/50 hover:bg-surface/70 hover:text-ink"
        >
          <span className="grid h-[22px] w-[22px] place-items-center rounded-full border border-line bg-surface">
            <Plus size={12} strokeWidth={2.4} />
          </span>
          <span className="text-[10.5px] font-bold leading-none">Pull model</span>
        </button>
      </div>
    </section>
  );
}

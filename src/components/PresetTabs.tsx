import { PRESETS } from "../lib/presets";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";

export function PresetTabs() {
  const { activePreset, setActivePreset } = useApp();

  return (
    <div
      className="flex flex-wrap items-center justify-center gap-2"
      role="group"
      aria-label="Prompt presets"
    >
      {PRESETS.map((preset) => {
        const Icon = preset.icon;
        const active = preset.id === activePreset;
        return (
          <button
            key={preset.id}
            type="button"
            aria-pressed={active}
            title={`${preset.label} preset`}
            onClick={() => setActivePreset(preset.id)}
            className={cn(
              "group flex h-[80px] w-[80px] flex-col items-center justify-center gap-2 rounded-[12px] border text-[11.5px] font-semibold transition duration-200",
              active
                ? "border-transparent bg-solid text-solid-ink"
                : "border-line bg-surface text-ink-muted hover:border-line-strong hover:bg-subtle hover:text-ink",
            )}
          >
            <Icon
              size={19}
              strokeWidth={active ? 2.2 : 2}
              className="transition-transform duration-200 group-hover:scale-105"
            />
            <span className="leading-none tracking-[0.01em]">{preset.label}</span>
          </button>
        );
      })}
    </div>
  );
}

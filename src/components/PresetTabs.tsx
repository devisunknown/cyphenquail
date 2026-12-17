import { PRESETS } from "../lib/presets";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";

export function PresetTabs({
  size = "sm",
  className,
}: {
  size?: "sm" | "md";
  className?: string;
}) {
  const { activePreset, setActivePreset } = useApp();

  return (
    <div
      className={cn("flex items-center gap-1 overflow-x-auto no-scrollbar", className)}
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
            title={`${preset.label} preset — ${preset.placeholder}`}
            onClick={() => setActivePreset(preset.id)}
            className={cn(
              "flex shrink-0 items-center gap-1.5 rounded-full border font-bold transition duration-200 active:scale-[0.97]",
              size === "sm" ? "h-7 px-2.5 text-[10.5px]" : "h-8 px-3 text-[11.5px]",
              active
                ? "border-transparent bg-solid text-solid-ink"
                : "border-line bg-canvas/60 text-ink-muted hover:bg-subtle hover:text-ink",
            )}
          >
            <Icon size={12} strokeWidth={active ? 2.4 : 2.1} className="shrink-0" />
            <span className="leading-none">{preset.label}</span>
          </button>
        );
      })}
    </div>
  );
}

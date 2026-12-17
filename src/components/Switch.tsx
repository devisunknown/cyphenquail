import { cn } from "../lib/format";

interface SwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}

export function Switch({ checked, onChange, label, disabled = false }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative h-[26px] w-[46px] shrink-0 rounded-full border transition duration-200 ease-smooth active:scale-95 disabled:pointer-events-none disabled:opacity-40",
        checked ? "border-transparent bg-solid" : "border-line bg-subtle",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute top-[3px] h-[18px] w-[18px] rounded-full transition-all duration-200 ease-smooth",
          checked
            ? "left-[24px] bg-solid-ink"
            : "left-[3px] border border-line bg-surface",
        )}
      />
    </button>
  );
}

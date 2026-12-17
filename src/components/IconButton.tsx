import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../lib/format";

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Required accessible name; also used as the native tooltip. */
  label: string;
  variant?: "glass" | "plain" | "dark";
  size?: "md" | "sm";
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(
  function IconButton(
    { label, variant = "glass", size = "md", className, children, ...rest },
    ref,
  ) {
    return (
      <button
        ref={ref}
        type="button"
        aria-label={label}
        title={label}
        className={cn(
          "inline-flex shrink-0 items-center justify-center rounded-full transition duration-200 ease-smooth disabled:pointer-events-none disabled:opacity-40",
          size === "md" ? "h-11 w-11" : "h-9 w-9",
          variant === "glass" &&
            "border border-line bg-surface text-ink-muted hover:bg-subtle hover:text-ink active:scale-95",
          variant === "plain" &&
            "text-ink-muted hover:bg-subtle hover:text-ink active:scale-95",
          variant === "dark" &&
            "bg-solid text-solid-ink hover:opacity-90 active:scale-95",
          className,
        )}
        {...rest}
      >
        {children}
      </button>
    );
  },
);

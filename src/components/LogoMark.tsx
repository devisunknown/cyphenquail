import { APP_NAME } from "../lib/constants";
import { cn } from "../lib/format";

/**
 * Warm brand mark: a dark rounded tile with the "C" arc and an apricot dot.
 * Inverts automatically with the theme via the solid tokens.
 */
export function LogoMark({
  className,
  decorative = false,
}: {
  className?: string;
  decorative?: boolean;
}) {
  return (
    <span
      className={cn(
        "grid shrink-0 place-items-center rounded-[9px] bg-solid text-solid-ink",
        className,
      )}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : `${APP_NAME} logo`}
      aria-hidden={decorative || undefined}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className="h-[64%] w-[64%]"
        aria-hidden="true"
      >
        <path
          d="M14.9 8.2a5 5 0 1 0 0 7.6"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
        <circle cx="17.4" cy="12" r="1.9" fill="rgb(var(--peach))" />
      </svg>
    </span>
  );
}

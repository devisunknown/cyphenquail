import { APP_NAME } from "../lib/constants";
import { cn } from "../lib/format";

/**
 * Flat monochrome brand mark. Inverts automatically with the theme:
 * a dark square with a light "C" in light mode, and vice versa in dark mode.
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
        "grid shrink-0 place-items-center rounded-[7px] bg-solid text-solid-ink",
        className,
      )}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : `${APP_NAME} logo`}
      aria-hidden={decorative || undefined}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className="h-[62%] w-[62%]"
        aria-hidden="true"
      >
        <path
          d="M15.8 7.9a5.4 5.4 0 1 0 0 8.2"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
      </svg>
    </span>
  );
}

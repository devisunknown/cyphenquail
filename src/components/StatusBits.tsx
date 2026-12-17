import type { ReactNode } from "react";
import { cn } from "../lib/format";
import type { RiskLevel } from "../lib/api";

const STATUS_STYLES: Record<string, string> = {
  ok: "bg-good/10 text-good border-good/25",
  queued: "bg-subtle text-ink-muted border-line",
  pending: "bg-subtle text-ink-muted border-line",
  running: "bg-peach-soft text-ink border-peach/60",
  awaiting_approval: "bg-warn/15 text-warn border-warn/30",
  completed: "bg-good/10 text-good border-good/25",
  executed: "bg-good/10 text-good border-good/25",
  approved: "bg-good/10 text-good border-good/25",
  done: "bg-good/10 text-good border-good/25",
  failed: "bg-bad/10 text-bad border-bad/25",
  blocked: "bg-bad/10 text-bad border-bad/25",
  error: "bg-bad/10 text-bad border-bad/25",
  denied: "bg-bad/10 text-bad border-bad/25",
  cancelled: "bg-subtle text-ink-muted border-line",
  rejected: "bg-subtle text-ink-muted border-line",
};

const STATUS_LABELS: Record<string, string> = {
  ok: "OK",
  awaiting_approval: "Awaiting approval",
  running: "Running",
  queued: "Queued",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  pending: "Pending",
  done: "Done",
  blocked: "Blocked",
  executed: "Executed",
  rejected: "Rejected",
  approved: "Approved",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export function RunStatusPill({
  status,
  className,
}: {
  status: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-[9.5px] font-extrabold uppercase tracking-[0.07em]",
        STATUS_STYLES[status] ?? "bg-subtle text-ink-muted border-line",
        className,
      )}
    >
      {status === "running" ? (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-peach-deep" aria-hidden="true" />
      ) : null}
      {statusLabel(status)}
    </span>
  );
}

const RISK_STYLES: Record<string, string> = {
  low: "bg-subtle text-ink-muted border-line",
  medium: "bg-peach-soft text-ink border-peach/50",
  high: "bg-warn/15 text-warn border-warn/30",
  critical: "bg-bad/10 text-bad border-bad/30",
};

export function RiskBadge({
  risk,
  className,
}: {
  risk: RiskLevel | string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 text-[9px] font-extrabold uppercase tracking-[0.08em]",
        RISK_STYLES[risk] ?? RISK_STYLES.low,
        className,
      )}
    >
      {risk}
    </span>
  );
}

export function Chip({
  children,
  className,
  title,
}: {
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex max-w-full items-center gap-1 truncate rounded-full border border-line bg-canvas/70 px-2 py-0.5 text-[9.5px] font-bold text-ink-muted",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function JsonBlock({
  value,
  className,
}: {
  value: unknown;
  className?: string;
}) {
  let text: string;
  try {
    text = JSON.stringify(value, null, 2) ?? "null";
  } catch {
    text = String(value);
  }
  return (
    <pre
      className={cn(
        "max-h-[260px] overflow-auto whitespace-pre-wrap break-words rounded-xl border border-line bg-canvas/80 p-2.5 font-mono text-[10.5px] leading-relaxed text-ink-soft",
        className,
      )}
    >
      {text}
    </pre>
  );
}

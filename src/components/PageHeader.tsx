import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  subtitle: string;
  actions?: ReactNode;
}

export function PageHeader({ title, subtitle, actions }: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 pb-5">
      <div className="min-w-0">
        <h1 className="font-display text-[32px] leading-[1.1] tracking-[-0.015em] text-ink">
          {title}
        </h1>
        <p className="mt-2 max-w-[600px] text-[12.5px] font-medium leading-relaxed text-ink-muted">
          {subtitle}
        </p>
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

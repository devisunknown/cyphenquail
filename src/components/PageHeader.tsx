import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  subtitle: string;
  actions?: ReactNode;
}

export function PageHeader({ title, subtitle, actions }: PageHeaderProps) {
  return (
    <header className="flex items-end justify-between gap-4 pb-5">
      <div>
        <h1 className="text-[26px] font-bold leading-tight tracking-[-0.03em] text-ink">
          {title}
        </h1>
        <p className="mt-1 max-w-[560px] text-[12.5px] font-medium leading-relaxed text-ink-muted">
          {subtitle}
        </p>
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </header>
  );
}

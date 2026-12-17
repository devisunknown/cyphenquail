import { useApp } from "../lib/app-context";

export function Hero() {
  const { runtimeInfo } = useApp();
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const workspaceName = runtimeInfo?.workspace?.name;

  return (
    <section className="flex flex-col items-center text-center">
      <div className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface/80 px-3.5 py-1.5 text-[10.5px] font-bold text-ink-muted shadow-[0_1px_2px_rgba(96,64,42,0.05)] backdrop-blur-sm">
        <span className="h-1.5 w-1.5 rounded-full bg-peach-deep" aria-hidden="true" />
        <span>Local workspace</span>
        {runtimeInfo ? (
          <>
            <span aria-hidden="true" className="text-ink-faint">
              ·
            </span>
            <span>{runtimeInfo.tool_count} tools</span>
            <span aria-hidden="true" className="text-ink-faint">
              ·
            </span>
            <span>{runtimeInfo.agents.length} agents</span>
          </>
        ) : null}
      </div>
      <h1 className="mt-5 font-display text-[40px] leading-[1.08] tracking-[-0.02em] text-ink sm:text-[50px]">
        {greeting}.
      </h1>
      <p className="mx-auto mt-3 max-w-[520px] text-[14px] font-medium leading-relaxed text-ink-muted">
        {workspaceName ? (
          <>
            Ask, plan, or run agents on{" "}
            <span className="font-bold text-ink-soft">{workspaceName}</span> — everything
            stays on this machine.
          </>
        ) : (
          "Your local AI workspace — ask, plan, or run agents without anything leaving this machine."
        )}
      </p>
    </section>
  );
}

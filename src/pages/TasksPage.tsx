import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  ListTodo,
  Loader2,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { RiskBadge, RunStatusPill } from "../components/StatusBits";
import {
  getRun,
  listRuns,
  type RunDetail,
  type RunSummary,
  type RunTask,
} from "../lib/api";
import { cn, relativeTime } from "../lib/format";

interface FlatTask {
  run: RunSummary;
  task: RunTask;
}

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

const FILTERS: Array<{ id: string; label: string }> = [
  { id: "all", label: "All" },
  { id: "running", label: "In progress" },
  { id: "done", label: "Done" },
  { id: "failed", label: "Failed" },
];

function matchesFilter(task: RunTask, filter: string): boolean {
  if (filter === "all") return true;
  if (filter === "running") return task.status === "running" || task.status === "pending";
  if (filter === "done") return task.status === "done";
  if (filter === "failed") return task.status === "failed" || task.status === "blocked";
  return true;
}

function TaskStatusIcon({ status }: { status: string }) {
  if (status === "running") {
    return <Loader2 size={16} className="animate-spin text-peach-deep" />;
  }
  if (status === "done") {
    return <CheckCircle2 size={16} strokeWidth={2.3} className="text-good" />;
  }
  if (status === "failed" || status === "blocked") {
    return <XCircle size={16} strokeWidth={2.3} className="text-bad" />;
  }
  return <Clock size={16} strokeWidth={2.2} className="text-ink-faint" />;
}

export function TasksPage() {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [details, setDetails] = useState<Record<string, RunDetail>>({});
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");

  const load = useCallback(async (quiet = false) => {
    if (quiet) setRefreshing(true);
    else setLoading(true);
    try {
      const loaded = await listRuns(25);
      setRuns(loaded);
      setError("");
      const active = loaded.filter((run) => !TERMINAL.has(run.status));
      // Details for terminal runs rarely change; refresh active runs and any
      // run we don't have details for yet.
      const toFetch = loaded.filter((run) => {
        if (active.some((entry) => entry.run_id === run.run_id)) return true;
        return !(run.run_id in details);
      });
      if (toFetch.length > 0) {
        const settled = await Promise.allSettled(
          toFetch.map(async (run) => ({ id: run.run_id, detail: await getRun(run.run_id) })),
        );
        setDetails((prev) => {
          const next = { ...prev };
          for (const outcome of settled) {
            if (outcome.status === "fulfilled") {
              next[outcome.value.id] = outcome.value.detail;
            }
          }
          return next;
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      void load(true);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  const flatTasks = useMemo<FlatTask[]>(() => {
    const items: FlatTask[] = [];
    for (const run of runs) {
      const detail = details[run.run_id];
      if (!detail) continue;
      for (const task of detail.tasks) {
        items.push({ run, task });
      }
    }
    return items;
  }, [runs, details]);

  const counts = useMemo(() => {
    const result = { all: flatTasks.length, running: 0, done: 0, failed: 0 };
    for (const { task } of flatTasks) {
      if (task.status === "running" || task.status === "pending") result.running += 1;
      else if (task.status === "done") result.done += 1;
      else if (task.status === "failed" || task.status === "blocked") result.failed += 1;
    }
    return result;
  }, [flatTasks]);

  const visibleTasks = useMemo(
    () => flatTasks.filter(({ task }) => matchesFilter(task, filter)),
    [flatTasks, filter],
  );

  const waitingRuns = runs.filter((run) => run.status === "awaiting_approval");

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[980px] px-1 pb-8 pt-1">
        <PageHeader
          title="Tasks"
          subtitle="Every task created by your agent runs, pulled straight from the runtime. Click through to see the plan, tool calls and approval history for that run."
          actions={
            <button
              type="button"
              onClick={() => void load(true)}
              className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
            >
              <RefreshCw
                size={12}
                strokeWidth={2.4}
                className={cn(refreshing && "animate-spin")}
              />
              Refresh
            </button>
          }
        />

        {error ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-4 py-3">
            <p className="text-[11.5px] font-semibold text-bad">
              Could not load tasks: {error}
            </p>
            <button
              type="button"
              onClick={() => void load()}
              className="h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
            >
              Retry
            </button>
          </div>
        ) : null}

        {waitingRuns.length > 0 ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-warn/35 bg-warn/[0.08] px-4 py-3">
            <p className="flex items-center gap-2 text-[11.5px] font-bold text-ink">
              <ShieldAlert size={14} strokeWidth={2.3} className="shrink-0 text-warn" />
              {waitingRuns.length} {waitingRuns.length === 1 ? "run is" : "runs are"} paused
              waiting for your approval.
            </p>
            <button
              type="button"
              onClick={() => navigate(`/agents/${waitingRuns[0].run_id}`)}
              className="flex h-8 shrink-0 items-center gap-1.5 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink transition hover:opacity-90"
            >
              Review
              <ArrowRight size={11} strokeWidth={2.5} />
            </button>
          </div>
        ) : null}

        <div
          className="mb-3 flex items-center gap-1.5 overflow-x-auto pb-1 no-scrollbar"
          role="group"
          aria-label="Filter tasks"
        >
          {FILTERS.map((entry) => {
            const count =
              entry.id === "all"
                ? counts.all
                : entry.id === "running"
                  ? counts.running
                  : entry.id === "done"
                    ? counts.done
                    : counts.failed;
            const active = filter === entry.id;
            return (
              <button
                key={entry.id}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(entry.id)}
                className={cn(
                  "h-7 shrink-0 rounded-full border px-3 text-[10.5px] font-bold transition",
                  active
                    ? "border-transparent bg-solid text-solid-ink"
                    : "border-line bg-surface/70 text-ink-muted hover:bg-surface hover:text-ink",
                )}
              >
                {entry.label} {count}
              </button>
            );
          })}
        </div>

        {loading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }).map((_, index) => (
              <div
                key={index}
                className="h-[76px] animate-pulse rounded-2xl border border-line bg-surface/60"
              />
            ))}
          </div>
        ) : runs.length === 0 ? (
          <div className="flex flex-col items-center rounded-[22px] border border-line bg-surface/80 px-6 py-14 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-peach-soft text-ink">
              <ListTodo size={22} strokeWidth={1.9} />
            </span>
            <h2 className="mt-4 text-[16px] font-extrabold text-ink">No tasks yet</h2>
            <p className="mt-1 max-w-[340px] text-[11.5px] font-medium leading-relaxed text-ink-muted">
              Agent runs break work into tasks. Start a run and each task will be tracked here
              with its status, tool calls and approvals.
            </p>
            <button
              type="button"
              onClick={() => navigate("/agents")}
              className="mt-5 flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
            >
              <Bot size={13} strokeWidth={2.3} />
              Go to Agents
            </button>
          </div>
        ) : flatTasks.length === 0 ? (
          <div className="rounded-[22px] border border-dashed border-line bg-surface/60 px-6 py-10 text-center">
            <p className="text-[12.5px] font-bold text-ink">No tasks to show</p>
            <p className="mt-1 text-[11px] font-medium text-ink-muted">
              {runs.length} {runs.length === 1 ? "run exists" : "runs exist"} but none has
              produced tasks yet.
            </p>
          </div>
        ) : visibleTasks.length === 0 ? (
          <div className="rounded-[22px] border border-dashed border-line bg-surface/60 px-6 py-10 text-center">
            <p className="text-[12.5px] font-bold text-ink">No tasks match this filter</p>
            <button
              type="button"
              onClick={() => setFilter("all")}
              className="mt-3 h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
            >
              Show all tasks
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {visibleTasks.map(({ run, task }) => (
              <button
                key={`${run.run_id}-${task.id}`}
                type="button"
                onClick={() => navigate(`/agents/${run.run_id}`)}
                className="flex w-full items-start gap-3 rounded-2xl border border-line bg-surface/85 p-3 text-left transition duration-200 hover:border-peach/60 hover:bg-surface hover:shadow-card"
              >
                <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-canvas/70">
                  <TaskStatusIcon status={task.status} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-full border border-line bg-canvas/70 px-1.5 py-0.5 font-mono text-[8.5px] font-bold text-ink-faint">
                      {task.id}
                    </span>
                    <span className="truncate text-[12.5px] font-bold text-ink">
                      {task.title}
                    </span>
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5">
                    <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
                      {task.agent}
                    </span>
                    <RiskBadge risk={task.risk} />
                    <RunStatusPill status={task.status} />
                    <span className="text-[9.5px] font-semibold text-ink-faint">
                      {task.tool_calls} tool {task.tool_calls === 1 ? "call" : "calls"}
                    </span>
                    <span aria-hidden="true" className="text-ink-faint/50">
                      ·
                    </span>
                    <span className="min-w-0 truncate text-[9.5px] font-semibold text-ink-faint">
                      {run.request}
                    </span>
                  </span>
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1">
                  <span className="text-[9.5px] font-semibold text-ink-faint">
                    {relativeTime(run.updated_at * 1000)}
                  </span>
                  <ArrowRight size={13} strokeWidth={2.2} className="text-ink-faint" />
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

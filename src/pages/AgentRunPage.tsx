import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  ChevronDown,
  Clock,
  Loader2,
  OctagonX,
  ShieldAlert,
  Square,
  XCircle,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import {
  JsonBlock,
  RiskBadge,
  RunStatusPill,
} from "../components/StatusBits";
import { useApp } from "../lib/app-context";
import {
  cancelRun,
  decideApproval,
  getRun,
  getRunEvents,
  type RunDetail,
  type RunEvent,
  type RunTask,
  type TaskStep,
} from "../lib/api";
import { cn, relativeTime } from "../lib/format";

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

function formatTime(seconds: number): string {
  const date = new Date(seconds * 1000);
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function StepIcon({ step }: { step: TaskStep }) {
  if (step.kind === "tool") {
    return step.success === false ? (
      <XCircle size={12} strokeWidth={2.4} className="text-bad" />
    ) : (
      <CheckCircle2 size={12} strokeWidth={2.4} className="text-good" />
    );
  }
  if (step.kind === "error") {
    return <OctagonX size={12} strokeWidth={2.4} className="text-bad" />;
  }
  if (step.kind === "approval") {
    return <ShieldAlert size={12} strokeWidth={2.4} className="text-warn" />;
  }
  if (step.kind === "plan") {
    return <Clock size={12} strokeWidth={2.4} className="text-ink-faint" />;
  }
  return <Bot size={12} strokeWidth={2.2} className="text-ink-faint" />;
}

function StepRow({ step }: { step: TaskStep }) {
  const [open, setOpen] = useState(false);
  const hasDetail =
    (step.arguments && Object.keys(step.arguments).length > 0) ||
    step.result !== undefined;
  const label = step.kind.charAt(0).toUpperCase() + step.kind.slice(1);

  return (
    <li className="rounded-xl border border-line bg-canvas/60">
      <div className="flex items-start gap-2 px-2.5 py-2">
        <span className="mt-0.5 shrink-0">
          <StepIcon step={step} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[9px] font-extrabold uppercase tracking-[0.09em] text-ink-faint">
              {label}
              {step.step ? ` ${step.step}` : ""}
            </span>
            {step.tool_name ? (
              <span className="break-all font-mono text-[10px] font-bold text-ink">
                {step.tool_name}
              </span>
            ) : null}
          </div>
          {step.text ? (
            <p className="mt-0.5 whitespace-pre-wrap break-words text-[11px] font-medium leading-relaxed text-ink-soft">
              {step.text}
            </p>
          ) : null}
          {hasDetail ? (
            <button
              type="button"
              onClick={() => setOpen((value) => !value)}
              aria-expanded={open}
              className="mt-1 inline-flex items-center gap-1 rounded-full text-[9.5px] font-bold text-ink-faint transition hover:text-ink"
            >
              {open ? "Hide details" : "Show details"}
              <ChevronDown
                size={10}
                strokeWidth={2.6}
                className={cn("transition-transform", open && "rotate-180")}
              />
            </button>
          ) : null}
          {open ? (
            <div className="mt-1.5 space-y-1.5">
              {step.arguments && Object.keys(step.arguments).length > 0 ? (
                <JsonBlock value={step.arguments} className="max-h-[160px]" />
              ) : null}
              {step.result !== undefined ? (
                <JsonBlock value={step.result} className="max-h-[200px]" />
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </li>
  );
}

const TASK_STATUS_STYLES: Record<string, string> = {
  pending: "border-line bg-subtle text-ink-muted",
  running: "border-peach/60 bg-peach-soft text-ink",
  done: "border-good/25 bg-good/10 text-good",
  failed: "border-bad/25 bg-bad/10 text-bad",
  blocked: "border-bad/25 bg-bad/10 text-bad",
};

function TaskCard({
  task,
  current,
}: {
  task: RunTask;
  current: boolean;
}) {
  const [showResult, setShowResult] = useState(false);
  const steps = task.steps ?? [];

  return (
    <article
      className={cn(
        "rounded-2xl border bg-surface/85 p-3.5 transition",
        current
          ? "border-peach/70 bg-surface shadow-card"
          : "border-line hover:border-peach/45",
      )}
    >
      <div className="flex flex-wrap items-start gap-2.5">
        <span
          className={cn(
            "grid h-8 w-8 shrink-0 place-items-center rounded-xl",
            task.status === "running"
              ? "bg-peach-soft text-ink"
              : task.status === "done"
                ? "bg-good/10 text-good"
                : task.status === "failed" || task.status === "blocked"
                  ? "bg-bad/10 text-bad"
                  : "bg-subtle text-ink-muted",
          )}
        >
          {task.status === "running" ? (
            <Loader2 size={14} className="animate-spin" />
          ) : task.status === "done" ? (
            <CheckCircle2 size={14} strokeWidth={2.3} />
          ) : task.status === "failed" || task.status === "blocked" ? (
            <XCircle size={14} strokeWidth={2.3} />
          ) : (
            <Clock size={14} strokeWidth={2.2} />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="rounded-full border border-line bg-canvas/70 px-1.5 py-0.5 font-mono text-[8.5px] font-bold text-ink-faint">
              {task.id}
            </span>
            <h3 className="text-[12.5px] font-extrabold leading-snug text-ink">
              {task.title}
            </h3>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
              {task.agent}
            </span>
            <span
              className={cn(
                "rounded-full border px-2 py-0.5 text-[8.5px] font-extrabold uppercase tracking-[0.07em]",
                TASK_STATUS_STYLES[task.status] ?? TASK_STATUS_STYLES.pending,
              )}
            >
              {task.status}
            </span>
            <RiskBadge risk={task.risk} />
            {task.writes_files ? (
              <span className="rounded-full border border-line px-2 py-0.5 text-[8.5px] font-bold text-ink-faint">
                writes files
              </span>
            ) : null}
            <span className="text-[9px] font-semibold text-ink-faint">
              {task.tool_calls} tool {task.tool_calls === 1 ? "call" : "calls"} ·{" "}
              {task.attempts} {task.attempts === 1 ? "attempt" : "attempts"}
            </span>
          </div>
          {task.description ? (
            <p className="mt-1.5 text-[11px] font-medium leading-relaxed text-ink-muted">
              {task.description}
            </p>
          ) : null}
          {task.required_tools.length > 0 ? (
            <div className="mt-1.5 flex flex-wrap items-center gap-1">
              <span className="text-[9px] font-extrabold uppercase tracking-[0.08em] text-ink-faint">
                Tools
              </span>
              {task.required_tools.map((tool) => (
                <span
                  key={tool}
                  className="rounded-full border border-line bg-canvas/70 px-1.5 py-0.5 font-mono text-[8.5px] font-semibold text-ink-soft"
                >
                  {tool}
                </span>
              ))}
            </div>
          ) : null}
          {task.expected_output ? (
            <p className="mt-1.5 text-[10px] font-medium text-ink-faint">
              Expected: {task.expected_output}
            </p>
          ) : null}
        </div>
      </div>

      {steps.length > 0 ? (
        <ol className="mt-3 space-y-1.5">
          {steps.map((step, index) => (
            <StepRow key={`${task.id}-${index}-${step.kind}`} step={step} />
          ))}
        </ol>
      ) : null}

      {task.result ? (
        <div className="mt-3 border-t border-line/70 pt-2.5">
          <button
            type="button"
            onClick={() => setShowResult((value) => !value)}
            aria-expanded={showResult}
            className="flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-[0.09em] text-ink-muted transition hover:text-ink"
          >
            <ChevronDown
              size={12}
              strokeWidth={2.5}
              className={cn("transition-transform", showResult && "rotate-180")}
            />
            {showResult ? "Hide result" : "Show result"}
          </button>
          {showResult ? (
            <p className="mt-2 whitespace-pre-wrap break-words rounded-xl border border-line bg-canvas/70 p-2.5 text-[11px] font-medium leading-relaxed text-ink-soft">
              {task.result}
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export function AgentRunPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();
  const { refreshApprovals } = useApp();

  const [run, setRun] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [reason, setReason] = useState("");
  const [deciding, setDeciding] = useState(false);
  const [decisionError, setDecisionError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState("");

  const lastSeqRef = useRef(0);
  const runStatusRef = useRef<string>("");

  const loadRun = useCallback(async () => {
    if (!runId) return;
    try {
      const detail = await getRun(runId);
      setRun(detail);
      runStatusRef.current = detail.status;
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  const loadEvents = useCallback(async () => {
    if (!runId) return;
    try {
      const batch = await getRunEvents(runId, lastSeqRef.current);
      if (batch.length > 0) {
        const nextSeq = batch[batch.length - 1].seq;
        lastSeqRef.current = Math.max(lastSeqRef.current, nextSeq);
        setEvents((prev) => {
          const seen = new Set(prev.map((event) => event.seq));
          return [...prev, ...batch.filter((event) => !seen.has(event.seq))];
        });
      }
    } catch {
      /* events are best-effort */
    }
  }, [runId]);

  useEffect(() => {
    setRun(null);
    setEvents([]);
    setLoading(true);
    setError("");
    lastSeqRef.current = 0;
    runStatusRef.current = "";
    void loadRun();
    void loadEvents();
  }, [runId, loadRun, loadEvents]);

  useEffect(() => {
    if (!runId) return;
    const timer = window.setInterval(() => {
      void loadRun();
      void loadEvents();
    }, 1800);
    return () => window.clearInterval(timer);
  }, [runId, loadRun, loadEvents]);

  const decide = async (decision: "approve" | "reject") => {
    const approval = run?.pending_approval;
    if (!approval || deciding) return;
    setDeciding(true);
    setDecisionError("");
    try {
      await decideApproval(approval.approval_id, decision, reason || undefined);
      setReason("");
      void refreshApprovals();
      await loadRun();
      await loadEvents();
    } catch (err) {
      setDecisionError(err instanceof Error ? err.message : String(err));
    } finally {
      setDeciding(false);
    }
  };

  const stopRun = async () => {
    if (!runId || cancelling) return;
    setCancelling(true);
    setCancelError("");
    try {
      const detail = await cancelRun(runId);
      setRun(detail);
      void refreshApprovals();
      await loadEvents();
    } catch (err) {
      setCancelError(err instanceof Error ? err.message : String(err));
    } finally {
      setCancelling(false);
    }
  };

  if (loading && !run) {
    return (
      <div className="h-full overflow-y-auto no-scrollbar">
        <div className="mx-auto w-full max-w-[960px] px-1 pb-8 pt-1">
          <div className="h-8 w-40 animate-pulse rounded-full bg-subtle" />
          <div className="mt-4 h-[120px] animate-pulse rounded-[24px] border border-line bg-surface/60" />
          <div className="mt-3 h-[220px] animate-pulse rounded-[24px] border border-line bg-surface/60" />
        </div>
      </div>
    );
  }

  if (error && !run) {
    return (
      <div className="h-full overflow-y-auto no-scrollbar">
        <div className="mx-auto w-full max-w-[960px] px-1 pb-8 pt-1">
          <Link
            to="/agents"
            className="inline-flex items-center gap-1.5 text-[11px] font-bold text-ink-muted transition hover:text-ink"
          >
            <ArrowLeft size={13} strokeWidth={2.4} />
            Back to agents
          </Link>
          <div className="mt-4 rounded-[22px] border border-bad/25 bg-bad/[0.06] px-4 py-4">
            <p className="text-[12px] font-bold text-bad">
              Could not load run {runId}: {error}
            </p>
            <button
              type="button"
              onClick={() => void loadRun()}
              className="mt-3 h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
            >
              Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!run) return null;

  const active = !TERMINAL.has(run.status);
  const pending = run.pending_approval ?? null;
  const tasks = run.tasks ?? [];
  const visibleEvents = events.slice(-40);

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[980px] px-1 pb-8 pt-1">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <Link
            to="/agents"
            className="inline-flex items-center gap-1.5 text-[11px] font-bold text-ink-muted transition hover:text-ink"
          >
            <ArrowLeft size={13} strokeWidth={2.4} />
            Back to agents
          </Link>
          <div className="flex flex-wrap items-center gap-1.5">
            {active ? (
              <button
                type="button"
                onClick={() => void stopRun()}
                disabled={cancelling}
                className="flex h-8 items-center gap-1.5 rounded-full border border-bad/25 bg-bad/10 px-3 text-[10.5px] font-bold text-bad transition hover:bg-bad/15 active:scale-[0.98] disabled:opacity-50"
              >
                {cancelling ? (
                  <Loader2 size={12} className="animate-spin" />
                ) : (
                  <Square size={10} fill="currentColor" strokeWidth={0} />
                )}
                {cancelling ? "Cancelling…" : "Cancel run"}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  navigate("/agents");
                }}
                className="flex h-8 items-center gap-1.5 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink transition hover:opacity-90"
              >
                Start another run
              </button>
            )}
          </div>
        </div>

        {cancelError ? (
          <p
            className="mb-3 rounded-2xl border border-bad/25 bg-bad/[0.06] px-3.5 py-2.5 text-[11px] font-bold text-bad"
            role="alert"
          >
            {cancelError}
          </p>
        ) : null}

        <PageHeader
          title="Agent run"
          subtitle={run.request}
          actions={<RunStatusPill status={run.status} />}
        />

        {/* Summary card */}
        <section className="rounded-[24px] border border-line bg-surface p-4 shadow-card sm:p-5">
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-line bg-canvas/60 px-3 py-2">
              <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Run id
              </p>
              <p className="mt-0.5 break-all font-mono text-[10.5px] font-bold text-ink">
                {run.run_id}
              </p>
            </div>
            <div className="rounded-xl border border-line bg-canvas/60 px-3 py-2">
              <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Model
              </p>
              <p className="mt-0.5 truncate text-[11px] font-bold text-ink">{run.model}</p>
            </div>
            <div className="rounded-xl border border-line bg-canvas/60 px-3 py-2">
              <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Agent
              </p>
              <p className="mt-0.5 truncate text-[11px] font-bold text-ink">
                {run.agent ?? "Auto — planner routes"}
              </p>
            </div>
            <div className="rounded-xl border border-line bg-canvas/60 px-3 py-2">
              <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Tasks
              </p>
              <p className="mt-0.5 truncate text-[11px] font-bold text-ink">
                {run.counts.done}/{run.counts.total} done
                {run.counts.failed > 0 ? ` · ${run.counts.failed} failed` : ""}
              </p>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] font-semibold text-ink-faint">
            <span>Created {relativeTime(run.created_at * 1000)}</span>
            <span aria-hidden="true">·</span>
            <span>Updated {relativeTime(run.updated_at * 1000)}</span>
            <span aria-hidden="true">·</span>
            <span className="break-all font-mono">{run.workspace}</span>
            <span aria-hidden="true">·</span>
            <span>{run.event_count} events</span>
          </div>

          {run.plan?.summary ? (
            <div className="mt-3 rounded-xl border border-line bg-canvas/60 px-3 py-2.5">
              <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Plan
              </p>
              <p className="mt-1 whitespace-pre-wrap text-[11.5px] font-medium leading-relaxed text-ink-soft">
                {run.plan.summary}
              </p>
            </div>
          ) : null}
        </section>

        {/* Pending approval */}
        {pending ? (
          <section className="mt-4 rounded-[24px] border border-warn/40 bg-surface p-4 shadow-card sm:p-5">
            <div className="flex items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-warn/15 text-warn">
                <ShieldAlert size={18} strokeWidth={2.2} />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="text-[14px] font-extrabold text-ink">
                  Waiting for your approval
                </h2>
                <p className="mt-0.5 text-[11px] font-medium leading-relaxed text-ink-muted">
                  The run is paused. It cannot continue, and the agent cannot approve its
                  own request, until you decide.
                </p>
              </div>
            </div>

            <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
              <span className="break-all font-mono text-[12px] font-bold text-ink">
                {pending.approval.tool_name}
              </span>
              <RiskBadge risk={pending.approval.risk} />
              <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
                {pending.approval.agent}
              </span>
              {pending.approval.task_id ? (
                <span className="rounded-full border border-line px-2 py-0.5 font-mono text-[8.5px] font-bold text-ink-faint">
                  task {pending.approval.task_id}
                </span>
              ) : null}
              <span className="text-[9.5px] font-semibold text-ink-faint">
                requested {formatTime(pending.created_at)}
              </span>
            </div>

            {pending.approval.summary ? (
              <p className="mt-2 text-[11.5px] font-semibold leading-relaxed text-ink-soft">
                {pending.approval.summary}
              </p>
            ) : null}

            {pending.approval.reason ? (
              <div className="mt-2.5 rounded-xl border border-line bg-canvas/70 px-3 py-2.5">
                <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                  Why the agent wants this
                </p>
                <p className="mt-1 whitespace-pre-wrap text-[11px] font-medium leading-relaxed text-ink-soft">
                  {pending.approval.reason}
                </p>
              </div>
            ) : null}

            <div className="mt-2.5">
              <p className="mb-1 text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                Arguments
              </p>
              <JsonBlock value={pending.approval.arguments} className="max-h-[220px]" />
            </div>

            {pending.approval.permissions.length > 0 ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[9px] font-extrabold uppercase tracking-[0.08em] text-ink-faint">
                  Permissions
                </span>
                {pending.approval.permissions.map((permission) => (
                  <span
                    key={permission}
                    className="rounded-full border border-line bg-canvas/70 px-2 py-0.5 font-mono text-[9px] font-semibold text-ink-soft"
                  >
                    {permission}
                  </span>
                ))}
              </div>
            ) : null}

            <label className="mt-3 block">
              <span className="mb-1 block text-[9px] font-extrabold uppercase tracking-[0.1em] text-ink-faint">
                Note for the audit log (optional)
              </span>
              <input
                type="text"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                placeholder="Why you approved or rejected this call…"
                className="h-9 w-full rounded-xl border border-line bg-canvas/70 px-3 text-[11.5px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint focus:border-peach/70 focus-visible:ring-2 focus-visible:ring-peach/20"
              />
            </label>

            {decisionError ? (
              <p className="mt-2 text-[11px] font-semibold text-bad" role="alert">
                {decisionError}
              </p>
            ) : null}

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={deciding}
                onClick={() => void decide("reject")}
                className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-4 text-[11.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-[0.98] disabled:opacity-50"
              >
                <XCircle size={13} strokeWidth={2.3} />
                Reject
              </button>
              <button
                type="button"
                disabled={deciding}
                onClick={() => void decide("approve")}
                className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:opacity-50"
              >
                {deciding ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <CheckCircle2 size={13} strokeWidth={2.3} />
                )}
                Approve &amp; continue
              </button>
            </div>
          </section>
        ) : null}

        {/* Tasks */}
        <section className="mt-5" aria-labelledby="run-tasks-heading">
          <div className="mb-2 flex items-baseline justify-between gap-2 px-1">
            <h2
              id="run-tasks-heading"
              className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Tasks
            </h2>
            <span className="text-[10px] font-bold text-ink-faint">
              {tasks.length} {tasks.length === 1 ? "task" : "tasks"}
            </span>
          </div>

          {tasks.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line bg-surface/50 px-4 py-5 text-center">
              <p className="text-[12px] font-bold text-ink">
                {active ? "Planning tasks…" : "No tasks were created for this run."}
              </p>
              {run.error ? (
                <p className="mt-1.5 whitespace-pre-wrap text-[11px] font-semibold text-bad">
                  {run.error}
                </p>
              ) : null}
            </div>
          ) : (
            <div className="flex flex-col gap-2.5">
              {tasks.map((task) => (
                <TaskCard
                  key={task.id}
                  task={task}
                  current={active && run.current_task_id === task.id}
                />
              ))}
            </div>
          )}
        </section>

        {/* Final result / error */}
        {run.final_result || run.error ? (
          <section className="mt-5" aria-labelledby="run-result-heading">
            <h2
              id="run-result-heading"
              className="mb-2 px-1 text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              {run.status === "failed" ? "Failure" : "Final answer"}
            </h2>
            {run.error ? (
              <div className="mb-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-3.5 py-2.5">
                <p className="whitespace-pre-wrap text-[11px] font-semibold leading-relaxed text-bad">
                  {run.error}
                </p>
              </div>
            ) : null}
            {run.final_result ? (
              <div className="rounded-[24px] border border-line bg-surface p-4 shadow-card sm:p-5">
                <p className="whitespace-pre-wrap break-words text-[12.5px] font-medium leading-relaxed text-ink">
                  {run.final_result}
                </p>
              </div>
            ) : null}
          </section>
        ) : null}

        {/* Approvals history */}
        {run.approvals.length > 0 ? (
          <section className="mt-5" aria-labelledby="run-approvals-heading">
            <h2
              id="run-approvals-heading"
              className="mb-2 px-1 text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Approvals
            </h2>
            <div className="flex flex-col gap-2">
              {run.approvals.map((approval) => (
                <div
                  key={approval.approval_id}
                  className="flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface/80 px-3.5 py-2.5"
                >
                  <RunStatusPill status={approval.status} />
                  <span className="break-all font-mono text-[11px] font-bold text-ink">
                    {approval.approval.tool_name}
                  </span>
                  <RiskBadge risk={approval.approval.risk} />
                  {approval.task_id ? (
                    <span className="rounded-full border border-line px-2 py-0.5 font-mono text-[8.5px] font-bold text-ink-faint">
                      task {approval.task_id}
                    </span>
                  ) : null}
                  {approval.reason ? (
                    <span className="min-w-0 flex-1 truncate text-[10.5px] font-medium text-ink-muted">
                      “{approval.reason}”
                    </span>
                  ) : null}
                  <span className="ml-auto text-[9.5px] font-semibold text-ink-faint">
                    {formatTime(approval.decided_at ?? approval.created_at)}
                  </span>
                </div>
              ))}
            </div>
          </section>
        ) : null}

        {/* Events */}
        {visibleEvents.length > 0 ? (
          <section className="mt-5" aria-labelledby="run-events-heading">
            <div className="mb-2 flex items-baseline justify-between gap-2 px-1">
              <h2
                id="run-events-heading"
                className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
              >
                Event log
              </h2>
              <span className="text-[10px] font-bold text-ink-faint">
                latest {visibleEvents.length} of {run.event_count}
              </span>
            </div>
            <ol className="rounded-2xl border border-line bg-surface/80 p-2.5">
              {visibleEvents.map((event) => (
                <li
                  key={event.seq}
                  className="flex items-start gap-2.5 border-b border-line/50 px-1.5 py-1.5 last:border-b-0"
                >
                  <span className="w-9 shrink-0 font-mono text-[9px] font-bold text-ink-faint">
                    #{event.seq}
                  </span>
                  <span className="w-[92px] shrink-0 font-mono text-[9.5px] font-semibold text-ink-faint">
                    {formatTime(event.timestamp)}
                  </span>
                  <span className="shrink-0 rounded-full bg-subtle px-2 py-0.5 font-mono text-[9px] font-bold text-ink-soft">
                    {event.type}
                  </span>
                  <span className="min-w-0 flex-1 truncate font-mono text-[9.5px] font-medium text-ink-muted">
                    {JSON.stringify(event.data)}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        ) : null}
      </div>
    </div>
  );
}

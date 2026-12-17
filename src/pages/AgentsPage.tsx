import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronDown,
  Code2,
  FileText,
  FlaskConical,
  ListChecks,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Workflow,
  Wrench,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import {
  JsonBlock,
  RiskBadge,
  RunStatusPill,
} from "../components/StatusBits";
import { useApp } from "../lib/app-context";
import {
  decideApproval,
  listRuns,
  startAgentRun,
  type AgentProfile,
  type ApprovalRecord,
  type RunSummary,
} from "../lib/api";
import { cn, relativeTime } from "../lib/format";

const AGENT_ICONS: Record<string, LucideIcon> = {
  orchestrator: Workflow,
  planner: ListChecks,
  coding: Code2,
  document: FileText,
  research: Search,
  testing: FlaskConical,
  reviewer: ShieldCheck,
};

function agentIcon(id: string): LucideIcon {
  return AGENT_ICONS[id] ?? Bot;
}

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

function isActiveRun(run: RunSummary): boolean {
  return !TERMINAL.has(run.status);
}

export function AgentsPage() {
  const navigate = useNavigate();
  const {
    runtimeInfo,
    runtimeError,
    runtimeLoading,
    refreshRuntime,
    pendingApprovals,
    refreshApprovals,
    models,
    activeModel,
    openPullModal,
  } = useApp();

  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState("");
  const [runsRefreshing, setRunsRefreshing] = useState(false);

  const [request, setRequest] = useState("");
  const [forcedAgent, setForcedAgent] = useState("");
  const [modelName, setModelName] = useState(activeModel?.name ?? "");
  const [maxTasks, setMaxTasks] = useState(4);
  const [submitting, setSubmitting] = useState(false);
  const [launchError, setLaunchError] = useState("");

  const [expandedAgent, setExpandedAgent] = useState<string | null>(null);
  const [approvalBusyId, setApprovalBusyId] = useState<string | null>(null);
  const [approvalError, setApprovalError] = useState("");
  const [approvalNotice, setApprovalNotice] = useState("");

  useEffect(() => {
    if (!modelName && activeModel) setModelName(activeModel.name);
  }, [activeModel, modelName]);

  const loadRuns = useCallback(async (quiet = false) => {
    if (quiet) setRunsRefreshing(true);
    else setRunsLoading(true);
    try {
      const loaded = await listRuns(30);
      setRuns(loaded);
      setRunsError("");
    } catch (error) {
      setRunsError(error instanceof Error ? error.message : String(error));
    } finally {
      setRunsLoading(false);
      setRunsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadRuns();
    const timer = window.setInterval(() => {
      void loadRuns(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [loadRuns]);

  const agentProfiles: AgentProfile[] = runtimeInfo?.agents ?? [];
  const specialistAgents = useMemo(
    () => agentProfiles.filter((agent) => agent.id !== "orchestrator" && agent.id !== "planner"),
    [agentProfiles],
  );

  const launch = async (event: FormEvent) => {
    event.preventDefault();
    const text = request.trim();
    if (!text) {
      setLaunchError("Describe what you want the agent to do.");
      return;
    }
    if (!modelName) {
      setLaunchError("Choose a model before starting a run.");
      return;
    }
    setLaunchError("");
    setSubmitting(true);
    try {
      const run = await startAgentRun({
        request: text,
        model: modelName,
        agent: forcedAgent || null,
        max_tasks: maxTasks,
        workspace: ".",
      });
      navigate(`/agents/${run.run_id}`);
    } catch (error) {
      setLaunchError(error instanceof Error ? error.message : String(error));
    } finally {
      setSubmitting(false);
    }
  };

  const decideDirectApproval = async (
    approval: ApprovalRecord,
    decision: "approve" | "reject",
  ) => {
    setApprovalBusyId(approval.approval_id);
    setApprovalError("");
    setApprovalNotice("");
    try {
      const response = await decideApproval(approval.approval_id, decision);
      if (decision === "reject") {
        setApprovalNotice(`Rejected ${approval.approval.tool_name}. Nothing was executed.`);
      } else if (response.result) {
        setApprovalNotice(
          response.result.success
            ? `Approved and ran ${approval.approval.tool_name}.`
            : `Approved ${approval.approval.tool_name}, but it did not succeed${response.result.error ? `: ${response.result.error.message}` : "."}`,
        );
      } else {
        setApprovalNotice("Approval recorded.");
      }
      await refreshApprovals();
    } catch (error) {
      setApprovalError(error instanceof Error ? error.message : String(error));
    } finally {
      setApprovalBusyId(null);
    }
  };

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[1080px] px-1 pb-8 pt-1">
        <PageHeader
          title="Agents"
          subtitle="Specialised agents plan the work, call tools through one guarded runtime, and pause for your approval before anything high-risk runs. Each profile has a hard permission cap."
          actions={
            <button
              type="button"
              onClick={() => {
                void refreshRuntime();
                void loadRuns(true);
                void refreshApprovals();
              }}
              className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
            >
              <RefreshCw
                size={12}
                strokeWidth={2.4}
                className={cn((runtimeLoading || runsRefreshing) && "animate-spin")}
              />
              Refresh
            </button>
          }
        />

        {runtimeError ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-4 py-3">
            <p className="text-[11.5px] font-semibold text-bad">
              Could not reach the agent runtime: {runtimeError}
            </p>
            <button
              type="button"
              onClick={() => void refreshRuntime()}
              className="h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
            >
              Retry
            </button>
          </div>
        ) : null}

        {/* Launch a run */}
        <section className="rounded-[24px] border border-line bg-surface p-4 shadow-card sm:p-5">
          <div className="flex items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-peach-soft text-ink">
              <Sparkles size={18} strokeWidth={2.1} />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-[15px] font-extrabold text-ink">Start an agent run</h2>
              <p className="mt-0.5 text-[11px] font-medium leading-relaxed text-ink-muted">
                The planner breaks your request into tasks and routes each one to a specialist
                agent. High and critical risk tool calls interrupt the run until you decide.
              </p>
            </div>
          </div>

          <form onSubmit={launch} className="mt-4 space-y-3">
            <label className="block">
              <span className="mb-1.5 block text-[9.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                What should the agent do?
              </span>
              <textarea
                value={request}
                onChange={(event) => setRequest(event.target.value)}
                rows={3}
                placeholder="Example: Review backend/runtime/policy.py for security issues and summarize any findings. Do not modify files."
                aria-label="Agent request"
                className="min-h-[84px] w-full resize-y rounded-2xl border border-line bg-canvas/70 px-3.5 py-2.5 text-[12.5px] font-medium leading-relaxed text-ink outline-none transition placeholder:font-medium placeholder:text-ink-faint focus:border-peach/70 focus-visible:ring-2 focus-visible:ring-peach/20"
              />
            </label>

            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <label className="block">
                <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                  Agent
                </span>
                <select
                  value={forcedAgent}
                  onChange={(event) => setForcedAgent(event.target.value)}
                  aria-label="Agent"
                  className="h-9 w-full rounded-xl border border-line bg-surface pl-2.5 pr-6 text-[11px] font-bold text-ink outline-none transition focus-visible:ring-2 focus-visible:ring-peach/25"
                >
                  <option value="">Auto — planner routes</option>
                  {specialistAgents.map((agent) => (
                    <option key={agent.id} value={agent.id}>
                      {agent.name} — {agent.description}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                  Model
                </span>
                <select
                  value={modelName}
                  onChange={(event) => setModelName(event.target.value)}
                  aria-label="Model"
                  disabled={models.length === 0}
                  className="h-9 w-full rounded-xl border border-line bg-surface pl-2.5 pr-6 text-[11px] font-bold text-ink outline-none transition focus-visible:ring-2 focus-visible:ring-peach/25 disabled:opacity-50"
                >
                  {models.length === 0 ? (
                    <option value="">No models installed</option>
                  ) : null}
                  {models.map((model) => (
                    <option key={model.name} value={model.name}>
                      {model.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                  Max tasks
                </span>
                <select
                  value={maxTasks}
                  onChange={(event) => setMaxTasks(Number(event.target.value))}
                  aria-label="Max tasks"
                  className="h-9 w-full rounded-xl border border-line bg-surface pl-2.5 pr-6 text-[11px] font-bold text-ink outline-none transition focus-visible:ring-2 focus-visible:ring-peach/25"
                >
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((count) => (
                    <option key={count} value={count}>
                      {count} {count === 1 ? "task" : "tasks"}
                    </option>
                  ))}
                </select>
              </label>

              <div className="block min-w-0">
                <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                  Workspace
                </span>
                <div
                  className="flex h-9 items-center truncate rounded-xl border border-line bg-canvas/60 px-2.5 font-mono text-[10px] font-semibold text-ink-muted"
                  title={runtimeInfo?.workspace.root ?? "Workspace root"}
                >
                  {runtimeInfo?.workspace.root ?? "Loading workspace…"}
                </div>
              </div>
            </div>

            {launchError ? (
              <p className="text-[11px] font-semibold text-bad" role="alert">
                {launchError}
              </p>
            ) : null}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[10px] font-medium text-ink-faint">
                Runs use the workspace above. Tools execute inside the Docker sandbox or
                through the guarded filesystem policy.
              </p>
              {models.length === 0 ? (
                <button
                  type="button"
                  onClick={openPullModal}
                  className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90"
                >
                  <Plus size={13} strokeWidth={2.5} />
                  Pull a model to run agents
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50"
                >
                  {submitting ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Play size={12} strokeWidth={2.5} />
                  )}
                  {submitting ? "Starting…" : "Start run"}
                </button>
              )}
            </div>
          </form>
        </section>

        {/* Pending approvals */}
        <section className="mt-5" aria-labelledby="pending-approvals-heading">
          <div className="mb-2 flex items-baseline justify-between gap-2 px-1">
            <h2
              id="pending-approvals-heading"
              className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Pending approvals
            </h2>
            <span className="text-[10px] font-bold text-ink-faint">
              {pendingApprovals.length} waiting
            </span>
          </div>

          {approvalNotice ? (
            <p className="mb-2 rounded-2xl border border-good/25 bg-good/[0.07] px-3.5 py-2.5 text-[11px] font-bold text-good" role="status">
              {approvalNotice}
            </p>
          ) : null}
          {approvalError ? (
            <p className="mb-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-3.5 py-2.5 text-[11px] font-bold text-bad" role="alert">
              {approvalError}
            </p>
          ) : null}

          {pendingApprovals.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-line bg-surface/50 px-4 py-3 text-[11px] font-medium text-ink-faint">
              Nothing needs your approval right now. High-risk tool calls from runs or direct
              executions show up here.
            </p>
          ) : (
            <div className="flex flex-col gap-2.5">
              {pendingApprovals.map((approval) => {
                const data = approval.approval;
                const busy = approvalBusyId === approval.approval_id;
                return (
                  <article
                    key={approval.approval_id}
                    className="rounded-2xl border border-warn/35 bg-surface p-3.5 shadow-card"
                  >
                    <div className="flex flex-wrap items-start gap-3">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-warn/15 text-warn">
                        <ShieldAlert size={16} strokeWidth={2.2} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[12px] font-bold text-ink">
                            {data.tool_name}
                          </span>
                          <RiskBadge risk={data.risk} />
                          <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
                            {data.agent}
                          </span>
                          <span className="rounded-full border border-line px-2 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.07em] text-ink-faint">
                            {approval.kind === "run" ? "Agent run" : "Direct call"}
                          </span>
                          <span className="text-[9.5px] font-semibold text-ink-faint">
                            {relativeTime(approval.created_at * 1000)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] font-medium leading-relaxed text-ink-muted">
                          {data.summary || data.reason}
                        </p>
                        <details className="mt-2">
                          <summary className="cursor-pointer text-[10px] font-bold text-ink-faint hover:text-ink">
                            Arguments &amp; reason
                          </summary>
                          <div className="mt-1.5 space-y-1.5">
                            {data.reason ? (
                              <p className="text-[10.5px] font-medium leading-relaxed text-ink-soft">
                                {data.reason}
                              </p>
                            ) : null}
                            <JsonBlock value={data.arguments} className="max-h-[160px]" />
                          </div>
                        </details>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {approval.run_id ? (
                          <button
                            type="button"
                            onClick={() => navigate(`/agents/${approval.run_id}`)}
                            className="flex h-8 items-center gap-1.5 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink transition hover:opacity-90"
                          >
                            Review in run
                            <ArrowRight size={11} strokeWidth={2.5} />
                          </button>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void decideDirectApproval(approval, "reject")}
                              className="flex h-8 items-center gap-1 rounded-full border border-line bg-surface px-3 text-[10.5px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink disabled:opacity-50"
                            >
                              <XCircle size={12} strokeWidth={2.3} />
                              Reject
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void decideDirectApproval(approval, "approve")}
                              className="flex h-8 items-center gap-1 rounded-full bg-solid px-3 text-[10.5px] font-bold text-solid-ink transition hover:opacity-90 disabled:opacity-50"
                            >
                              {busy ? (
                                <Loader2 size={12} className="animate-spin" />
                              ) : (
                                <CheckCircle2 size={12} strokeWidth={2.3} />
                              )}
                              Approve
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Agent profiles */}
        <section className="mt-6" aria-labelledby="profiles-heading">
          <div className="mb-2 flex items-baseline justify-between gap-2 px-1">
            <h2
              id="profiles-heading"
              className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Agent profiles
            </h2>
            <span className="text-[10px] font-bold text-ink-faint">
              {agentProfiles.length} profiles · permissions are hard caps
            </span>
          </div>

          {runtimeLoading && agentProfiles.length === 0 ? (
            <div className="grid gap-2.5 md:grid-cols-2">
              {Array.from({ length: 4 }).map((_, index) => (
                <div
                  key={index}
                  className="h-[148px] animate-pulse rounded-2xl border border-line bg-surface/60"
                />
              ))}
            </div>
          ) : (
            <div className="grid gap-2.5 md:grid-cols-2">
              {agentProfiles.map((agent) => {
                const Icon = agentIcon(agent.id);
                const expanded = expandedAgent === agent.id;
                return (
                  <article
                    key={agent.id}
                    className="flex flex-col rounded-2xl border border-line bg-surface/85 p-3.5 transition duration-200 hover:border-peach/55 hover:bg-surface"
                  >
                    <div className="flex items-start gap-3">
                      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
                        <Icon size={17} strokeWidth={2.1} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="text-[13px] font-extrabold text-ink">{agent.name}</h3>
                          <span className="rounded-full border border-line bg-canvas/70 px-2 py-0.5 font-mono text-[8.5px] font-semibold text-ink-faint">
                            {agent.id}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] font-medium leading-relaxed text-ink-muted">
                          {agent.description}
                        </p>
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-1.5">
                      <span className="rounded-full bg-subtle px-2 py-0.5 text-[9.5px] font-bold text-ink-soft">
                        {agent.tool_count} tools
                      </span>
                      <span className="rounded-full bg-subtle px-2 py-0.5 text-[9.5px] font-bold text-ink-soft">
                        {agent.max_steps} max steps
                      </span>
                      {agent.categories.map((category) => (
                        <span
                          key={category}
                          className="rounded-full border border-line px-2 py-0.5 text-[9px] font-bold capitalize text-ink-muted"
                        >
                          {category}
                        </span>
                      ))}
                    </div>

                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <ShieldCheck size={11} strokeWidth={2.3} className="shrink-0 text-ink-faint" />
                      {agent.permissions.map((permission) => (
                        <span
                          key={permission}
                          className="rounded-full border border-line bg-canvas/60 px-2 py-0.5 font-mono text-[8.5px] font-semibold text-ink-muted"
                        >
                          {permission}
                        </span>
                      ))}
                    </div>

                    <div className="mt-3 flex items-center justify-between gap-2 border-t border-line/70 pt-2.5">
                      <button
                        type="button"
                        onClick={() => setExpandedAgent(expanded ? null : agent.id)}
                        aria-expanded={expanded}
                        className="flex items-center gap-1 rounded-full px-1.5 py-1 text-[10px] font-bold text-ink-muted transition hover:text-ink"
                      >
                        <Wrench size={11} strokeWidth={2.3} />
                        {expanded ? "Hide tools" : `View ${agent.tool_count} tools`}
                        <ChevronDown
                          size={12}
                          strokeWidth={2.4}
                          className={cn("transition-transform", expanded && "rotate-180")}
                        />
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setForcedAgent(agent.id === "orchestrator" || agent.id === "planner" ? "" : agent.id);
                          setRequest("");
                          window.scrollTo({ top: 0, behavior: "smooth" });
                        }}
                        className="flex h-7 items-center gap-1 rounded-full border border-line bg-surface px-3 text-[10px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink"
                      >
                        Use in a run
                        <ArrowRight size={10} strokeWidth={2.5} />
                      </button>
                    </div>

                    {expanded ? (
                      <div className="mt-2.5 flex flex-wrap gap-1 rounded-xl border border-line bg-canvas/60 p-2">
                        {agent.tools.map((tool) => (
                          <button
                            key={tool}
                            type="button"
                            onClick={() => navigate("/tools")}
                            title={`Open ${tool} in Tools`}
                            className="rounded-full border border-line bg-surface px-2 py-0.5 font-mono text-[9px] font-semibold text-ink-soft transition hover:border-peach/60 hover:text-ink"
                          >
                            {tool}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Recent runs */}
        <section className="mt-6" aria-labelledby="runs-heading">
          <div className="mb-2 flex items-baseline justify-between gap-2 px-1">
            <h2
              id="runs-heading"
              className="text-[10.5px] font-extrabold uppercase tracking-[0.13em] text-ink-muted"
            >
              Recent runs
            </h2>
            <span className="text-[10px] font-bold text-ink-faint">
              {runs.length} {runs.length === 1 ? "run" : "runs"}
            </span>
          </div>

          {runsError ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-4 py-3">
              <p className="text-[11px] font-semibold text-bad">
                Could not load runs: {runsError}
              </p>
              <button
                type="button"
                onClick={() => void loadRuns()}
                className="h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
              >
                Retry
              </button>
            </div>
          ) : runsLoading ? (
            <div className="flex flex-col gap-2">
              {Array.from({ length: 3 }).map((_, index) => (
                <div
                  key={index}
                  className="h-[70px] animate-pulse rounded-2xl border border-line bg-surface/60"
                />
              ))}
            </div>
          ) : runs.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line bg-surface/50 px-4 py-5 text-center">
              <p className="text-[12px] font-bold text-ink">No agent runs yet</p>
              <p className="mt-1 text-[11px] font-medium text-ink-muted">
                Start a run above and its plan, tool calls and approvals will show up here.
              </p>
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              {runs.map((run) => (
                <button
                  key={run.run_id}
                  type="button"
                  onClick={() => navigate(`/agents/${run.run_id}`)}
                  className="flex w-full items-start gap-3 rounded-2xl border border-line bg-surface/85 p-3 text-left transition duration-200 hover:border-peach/60 hover:bg-surface hover:shadow-card"
                >
                  <span
                    className={cn(
                      "mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl",
                      isActiveRun(run) ? "bg-peach-soft text-ink" : "bg-subtle text-ink-muted",
                    )}
                  >
                    {isActiveRun(run) ? (
                      <Loader2
                        size={15}
                        strokeWidth={2.2}
                        className={cn(run.status === "running" && "animate-spin")}
                      />
                    ) : (
                      <Bot size={15} strokeWidth={2.1} />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-1.5">
                      <RunStatusPill status={run.status} />
                      <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
                        {run.counts.done}/{run.counts.total} tasks done
                      </span>
                      {run.pending_approval ? (
                        <span className="rounded-full bg-warn/15 px-2 py-0.5 text-[9px] font-extrabold text-warn">
                          Needs approval
                        </span>
                      ) : null}
                      <span className="text-[9.5px] font-semibold text-ink-faint">
                        {relativeTime(run.updated_at * 1000)}
                      </span>
                    </span>
                    <span className="mt-1 block truncate text-[12px] font-bold text-ink">
                      {run.request}
                    </span>
                    <span className="mt-0.5 block truncate text-[10px] font-semibold text-ink-faint">
                      {run.model} · {run.agent ?? "auto"} · {run.run_id}
                    </span>
                  </span>
                  <ChevronDown
                    size={15}
                    strokeWidth={2.2}
                    className="mt-1.5 shrink-0 -rotate-90 text-ink-faint"
                  />
                </button>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

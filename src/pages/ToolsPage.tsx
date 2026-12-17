import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  CheckCircle2,
  ChevronRight,
  Code2,
  Cpu,
  FileText,
  FlaskConical,
  Folder,
  FolderKanban,
  GitBranch,
  Globe,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Terminal,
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
  executeTool,
  listTools,
  type JsonSchemaProperty,
  type ToolDefinition,
  type ToolExecutionResponse,
} from "../lib/api";
import { cn } from "../lib/format";

const CATEGORY_ORDER = [
  "filesystem",
  "code",
  "terminal",
  "documents",
  "projects",
  "search",
  "testing",
  "git",
  "web",
  "system",
];

const CATEGORY_ICONS: Record<string, LucideIcon> = {
  filesystem: Folder,
  code: Code2,
  terminal: Terminal,
  documents: FileText,
  projects: FolderKanban,
  search: Search,
  testing: FlaskConical,
  git: GitBranch,
  web: Globe,
  system: Cpu,
};

function categoryIcon(category: string): LucideIcon {
  return CATEGORY_ICONS[category] ?? Wrench;
}

function resolveType(prop: JsonSchemaProperty): string {
  if (prop.type) return prop.type;
  if (prop.enum) return "string";
  if (prop.anyOf) {
    const types = prop.anyOf
      .map((entry) => entry.type)
      .filter((entry): entry is string => Boolean(entry) && entry !== "null");
    if (types.length) return types[0];
  }
  return "string";
}

const LONG_TEXT_KEYS =
  /(content|text|patch|body|readme|message|new_text|old_text|description|source|script|query)$/i;

function fieldLabel(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function initialFormValues(tool: ToolDefinition | undefined): Record<string, string> {
  const values: Record<string, string> = {};
  if (!tool) return values;
  const properties = tool.input_schema.properties ?? {};
  for (const [key, prop] of Object.entries(properties)) {
    const type = resolveType(prop);
    if (type === "boolean") {
      values[key] = prop.default === true ? "true" : "false";
    } else if (prop.default !== undefined && prop.default !== null) {
      values[key] =
        typeof prop.default === "object"
          ? JSON.stringify(prop.default)
          : String(prop.default);
    } else {
      values[key] = "";
    }
  }
  return values;
}

interface ApprovalOutcome {
  decision: "approve" | "reject";
  note: string;
}

export function ToolsPage() {
  const { runtimeInfo, refreshApprovals } = useApp();
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [agentFilter, setAgentFilter] = useState("");
  const [selectedName, setSelectedName] = useState("");

  const [runnerAgent, setRunnerAgent] = useState("coding");
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState("");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [result, setResult] = useState<ToolExecutionResponse | null>(null);
  const [approvalOutcome, setApprovalOutcome] = useState<ApprovalOutcome | null>(null);
  const [decisionReason, setDecisionReason] = useState("");
  const [deciding, setDeciding] = useState(false);
  const [decisionError, setDecisionError] = useState("");

  const loadTools = async () => {
    setLoading(true);
    setLoadError("");
    try {
      const loaded = await listTools();
      setTools(loaded);
      setSelectedName((current) => {
        if (current && loaded.some((tool) => tool.name === current)) return current;
        if (loaded.some((tool) => tool.name === "get_workspace_structure")) {
          return "get_workspace_structure";
        }
        return loaded[0]?.name ?? "";
      });
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadTools();
  }, []);

  const agentOptions = runtimeInfo?.agents ?? [];

  const counts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const tool of tools) {
      if (agentFilter && !(tool.agents ?? []).includes(agentFilter)) continue;
      map[tool.category] = (map[tool.category] ?? 0) + 1;
    }
    return map;
  }, [tools, agentFilter]);

  const visibleTools = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return tools
      .filter((tool) => {
        if (category !== "all" && tool.category !== category) return false;
        if (agentFilter && !(tool.agents ?? []).includes(agentFilter)) return false;
        if (!needle) return true;
        return (
          tool.name.toLowerCase().includes(needle) ||
          tool.description.toLowerCase().includes(needle) ||
          tool.tags.some((tag) => tag.toLowerCase().includes(needle))
        );
      })
      .sort((a, b) => {
        const ai = CATEGORY_ORDER.indexOf(a.category);
        const bi = CATEGORY_ORDER.indexOf(b.category);
        if (ai !== bi) return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi);
        return a.name.localeCompare(b.name);
      });
  }, [tools, category, agentFilter, search]);

  const selectedTool = useMemo(
    () => tools.find((tool) => tool.name === selectedName),
    [tools, selectedName],
  );

  const selectTool = (name: string) => {
    setSelectedName(name);
    setResult(null);
    setApprovalOutcome(null);
    setDecisionReason("");
    setFormError("");
    setRunError("");
    setDecisionError("");
  };

  useEffect(() => {
    setFormValues(initialFormValues(selectedTool));
    setFormError("");
    setRunError("");
    setDecisionError("");
  }, [selectedTool]);

  const schema = selectedTool?.input_schema;
  const properties = schema?.properties ?? {};
  const requiredFields = schema?.required ?? [];
  const hasFields = Object.keys(properties).length > 0;

  const buildArguments = (): { args: Record<string, unknown>; error: string } => {
    const args: Record<string, unknown> = {};
    for (const [key, prop] of Object.entries(properties)) {
      const required = requiredFields.includes(key);
      const raw = (formValues[key] ?? "").trim();
      const type = resolveType(prop);
      if (type === "boolean") {
        const isTrue = raw === "true";
        if (required || isTrue || prop.default !== undefined) args[key] = isTrue;
        continue;
      }
      if (!raw) {
        if (required) return { args, error: `"${fieldLabel(key)}" is required.` };
        continue;
      }
      if (prop.enum) {
        const match = prop.enum.find((option) => String(option) === raw);
        if (match === undefined) {
          return { args, error: `"${fieldLabel(key)}" must be one of: ${prop.enum.map(String).join(", ")}.` };
        }
        args[key] = match;
      } else if (type === "integer" || type === "number") {
        const numeric = Number(raw);
        if (Number.isNaN(numeric)) {
          return { args, error: `"${fieldLabel(key)}" must be a number.` };
        }
        if (type === "integer" && !Number.isInteger(numeric)) {
          return { args, error: `"${fieldLabel(key)}" must be a whole number.` };
        }
        args[key] = numeric;
      } else if (type === "array" || type === "object") {
        try {
          args[key] = JSON.parse(raw);
        } catch {
          return { args, error: `"${fieldLabel(key)}" must be valid JSON.` };
        }
      } else {
        args[key] = raw;
      }
    }
    return { args, error: "" };
  };

  const runTool = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedTool || running) return;
    const { args, error } = buildArguments();
    if (error) {
      setFormError(error);
      return;
    }
    setFormError("");
    setRunError("");
    setDecisionError("");
    setApprovalOutcome(null);
    setResult(null);
    setRunning(true);
    try {
      const response = await executeTool({
        tool_name: selectedTool.name,
        arguments: args,
        agent: runnerAgent,
        workspace: ".",
      });
      setResult(response);
      if (response.status === "approval_required") {
        void refreshApprovals();
      }
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  const decide = async (decision: "approve" | "reject") => {
    const approvalId = result?.approval_id ?? result?.approval?.approval_id;
    if (!approvalId || deciding) return;
    setDeciding(true);
    setDecisionError("");
    try {
      const response = await decideApproval(
        approvalId,
        decision,
        decisionReason || undefined,
      );
      if (decision === "reject") {
        setResult(null);
        setApprovalOutcome({
          decision,
          note: "Rejected — the tool was not executed. Nothing in the workspace changed.",
        });
      } else if (response.result) {
        setResult(response.result);
        setApprovalOutcome({
          decision,
          note: response.result.success
            ? "Approved and executed."
            : "Approved, but the tool did not succeed.",
        });
      } else {
        setApprovalOutcome({ decision, note: "Approval recorded." });
      }
      setDecisionReason("");
      void refreshApprovals();
    } catch (err) {
      setDecisionError(err instanceof Error ? err.message : String(err));
    } finally {
      setDeciding(false);
    }
  };

  const pendingApproval =
    result?.status === "approval_required" && !approvalOutcome
      ? (result.approval ?? null)
      : null;

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[1180px] px-1 pb-8 pt-1">
        <PageHeader
          title="Tools"
          subtitle="Every capability agents can call, served from one registry with typed inputs, permission caps, risk levels and human approval for high-risk calls."
          actions={
            <>
              <span className="rounded-full border border-line bg-surface px-3 py-1.5 text-[10px] font-bold text-ink-muted">
                {tools.length} tools ·{" "}
                {new Set(tools.map((tool) => tool.category)).size} categories
              </span>
              <button
                type="button"
                onClick={() => void loadTools()}
                className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
              >
                <RefreshCw size={12} strokeWidth={2.4} className={cn(loading && "animate-spin")} />
                Refresh
              </button>
            </>
          }
        />

        {loadError ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-4 py-3">
            <p className="text-[11.5px] font-semibold text-bad">
              Could not load the tool catalog: {loadError}
            </p>
            <button
              type="button"
              onClick={() => void loadTools()}
              className="h-8 rounded-full bg-solid px-3.5 text-[10.5px] font-bold text-solid-ink"
            >
              Retry
            </button>
          </div>
        ) : null}

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex h-9 min-w-[200px] flex-1 items-center rounded-full border border-line bg-surface/85 px-3.5 transition focus-within:border-peach/70 focus-within:ring-2 focus-within:ring-peach/20">
            <Search size={14} strokeWidth={2.1} className="shrink-0 text-ink-faint" />
            <input
              type="text"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search tools by name or description…"
              aria-label="Search tools"
              className="h-full min-w-0 flex-1 bg-transparent px-2 text-[12px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
            />
          </div>
          <select
            value={agentFilter}
            onChange={(event) => setAgentFilter(event.target.value)}
            aria-label="Filter tools by agent"
            className="h-9 rounded-full border border-line bg-surface/85 pl-3.5 pr-7 text-[11px] font-bold text-ink outline-none transition hover:bg-subtle focus-visible:ring-2 focus-visible:ring-peach/25"
          >
            <option value="">All agents</option>
            {agentOptions.map((agent) => (
              <option key={agent.id} value={agent.id}>
                Visible to {agent.name}
              </option>
            ))}
          </select>
        </div>

        <div
          className="mt-3 flex items-center gap-1.5 overflow-x-auto pb-1 no-scrollbar"
          role="group"
          aria-label="Tool categories"
        >
          <button
            type="button"
            aria-pressed={category === "all"}
            onClick={() => setCategory("all")}
            className={cn(
              "h-7 shrink-0 rounded-full border px-3 text-[10.5px] font-bold transition",
              category === "all"
                ? "border-transparent bg-solid text-solid-ink"
                : "border-line bg-surface/70 text-ink-muted hover:bg-surface hover:text-ink",
            )}
          >
            All {agentFilter ? Object.values(counts).reduce((a, b) => a + b, 0) : tools.length}
          </button>
          {CATEGORY_ORDER.filter((name) => (counts[name] ?? 0) > 0).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={category === name}
              onClick={() => setCategory(name)}
              className={cn(
                "h-7 shrink-0 rounded-full border px-3 text-[10.5px] font-bold capitalize transition",
                category === name
                  ? "border-transparent bg-solid text-solid-ink"
                  : "border-line bg-surface/70 text-ink-muted hover:bg-surface hover:text-ink",
              )}
            >
              {name} {counts[name] ?? 0}
            </button>
          ))}
        </div>

        <div className="mt-3 grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_400px]">
          {/* Catalog */}
          <div className="flex flex-col gap-2">
            {loading ? (
              Array.from({ length: 6 }).map((_, index) => (
                <div
                  key={index}
                  className="h-[74px] animate-pulse rounded-2xl border border-line bg-surface/60"
                />
              ))
            ) : visibleTools.length === 0 ? (
              <div className="rounded-[22px] border border-line bg-surface/80 px-6 py-12 text-center">
                <Wrench size={22} strokeWidth={1.9} className="mx-auto text-ink-faint" />
                <p className="mt-3 text-[13px] font-extrabold text-ink">No tools match these filters</p>
                <p className="mt-1 text-[11px] font-medium text-ink-muted">
                  Try another category, agent, or search term.
                </p>
              </div>
            ) : (
              visibleTools.map((tool) => {
                const Icon = categoryIcon(tool.category);
                const selected = tool.name === selectedName;
                return (
                  <article
                    key={tool.name}
                    className={cn(
                      "rounded-2xl border transition duration-200",
                      selected
                        ? "border-peach/70 bg-surface shadow-card"
                        : "border-line bg-surface/80 hover:border-peach/45 hover:bg-surface",
                    )}
                  >
                    <button
                      type="button"
                      onClick={() => selectTool(tool.name)}
                      aria-expanded={selected}
                      className="flex w-full items-start gap-3 p-3 text-left"
                    >
                      <span
                        className={cn(
                          "grid h-9 w-9 shrink-0 place-items-center rounded-xl",
                          selected ? "bg-peach-soft text-ink" : "bg-subtle text-ink-muted",
                        )}
                      >
                        <Icon size={15} strokeWidth={2.1} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="break-all font-mono text-[12px] font-bold text-ink">
                            {tool.name}
                          </span>
                          <RiskBadge risk={tool.risk} />
                          <span className="rounded-full bg-subtle px-2 py-0.5 text-[8.5px] font-extrabold uppercase tracking-[0.08em] text-ink-muted">
                            {tool.category}
                          </span>
                          {tool.modifies_filesystem ? (
                            <span className="rounded-full border border-line px-2 py-0.5 text-[8.5px] font-bold text-ink-faint">
                              writes files
                            </span>
                          ) : null}
                        </span>
                        <span className="mt-1 block text-[11px] font-medium leading-relaxed text-ink-muted">
                          {tool.description}
                        </span>

                        {selected ? (
                          <span className="mt-2.5 block space-y-2">
                            <span className="flex flex-wrap items-center gap-1.5">
                              {tool.permissions.map((permission) => (
                                <span
                                  key={permission}
                                  className="rounded-full border border-line bg-canvas/70 px-2 py-0.5 font-mono text-[9px] font-semibold text-ink-soft"
                                >
                                  {permission}
                                </span>
                              ))}
                              <span className="text-[9.5px] font-bold text-ink-faint">
                                timeout {tool.timeout_seconds}s
                              </span>
                            </span>
                            {tool.agents && tool.agents.length > 0 ? (
                              <span className="block text-[10px] font-semibold text-ink-muted">
                                Available to:{" "}
                                <span className="font-bold text-ink-soft">
                                  {tool.agents.join(", ")}
                                </span>
                              </span>
                            ) : null}
                            {Object.keys(tool.input_schema.properties ?? {}).length > 0 ? (
                              <span className="block space-y-1">
                                {Object.entries(tool.input_schema.properties ?? {}).map(
                                  ([key, prop]) => (
                                    <span
                                      key={key}
                                      className="flex flex-wrap items-baseline gap-1.5 text-[10px] leading-relaxed"
                                    >
                                      <code className="font-mono font-bold text-ink">
                                        {key}
                                      </code>
                                      <span className="font-mono text-[9px] text-peach-deep">
                                        {resolveType(prop)}
                                        {tool.input_schema.required?.includes(key) ? " · required" : ""}
                                      </span>
                                      {prop.description ? (
                                        <span className="text-ink-muted">— {prop.description}</span>
                                      ) : null}
                                    </span>
                                  ),
                                )}
                              </span>
                            ) : (
                              <span className="block text-[10px] font-medium text-ink-faint">
                                This tool takes no arguments.
                              </span>
                            )}
                          </span>
                        ) : null}
                      </span>
                      <ChevronRight
                        size={15}
                        strokeWidth={2.2}
                        className={cn(
                          "mt-0.5 shrink-0 text-ink-faint transition-transform duration-200",
                          selected && "rotate-90",
                        )}
                      />
                    </button>
                  </article>
                );
              })
            )}
          </div>

          {/* Runner */}
          <div className="flex flex-col gap-3 xl:sticky xl:top-0">
            <section className="rounded-[22px] border border-line bg-surface p-4 shadow-card">
              <div className="flex items-start gap-2.5">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
                  <Play size={15} strokeWidth={2.2} />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="text-[13px] font-extrabold text-ink">Run a tool directly</h2>
                  <p className="mt-0.5 text-[10.5px] font-medium leading-relaxed text-ink-muted">
                    Choose a tool in the catalog, fill its arguments, and run it through the
                    same permission checks agents use.
                  </p>
                </div>
              </div>

              {selectedTool ? (
                <form onSubmit={runTool} className="mt-3.5 space-y-3">
                  <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-canvas/70 px-3 py-2">
                    <span className="min-w-0 flex-1 break-all font-mono text-[11.5px] font-bold text-ink">
                      {selectedTool.name}
                    </span>
                    <RiskBadge risk={selectedTool.risk} />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <label className="block">
                      <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.1em] text-ink-faint">
                        Run as agent
                      </span>
                      <select
                        value={runnerAgent}
                        onChange={(event) => setRunnerAgent(event.target.value)}
                        aria-label="Run tool as agent"
                        className="h-9 w-full rounded-xl border border-line bg-surface pl-2.5 pr-6 text-[11px] font-bold text-ink outline-none transition focus-visible:ring-2 focus-visible:ring-peach/25"
                      >
                        {(agentOptions.length
                          ? agentOptions
                          : [{ id: "coding", name: "Coding" }]
                        ).map((agent) => (
                          <option key={agent.id} value={agent.id}>
                            {agent.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div>
                      <span className="mb-1 block text-[9.5px] font-extrabold uppercase tracking-[0.1em] text-ink-faint">
                        Workspace
                      </span>
                      <div
                        className="flex h-9 items-center truncate rounded-xl border border-line bg-canvas/60 px-2.5 font-mono text-[10px] font-semibold text-ink-muted"
                        title={runtimeInfo?.workspace.root ?? "Workspace root"}
                      >
                        {runtimeInfo?.workspace.root ?? "."}
                      </div>
                    </div>
                  </div>

                  {hasFields ? (
                    <div className="space-y-2.5">
                      {Object.entries(properties).map(([key, prop]) => {
                        const type = resolveType(prop);
                        const required = requiredFields.includes(key);
                        const value = formValues[key] ?? "";
                        const setValue = (next: string) =>
                          setFormValues((current) => ({ ...current, [key]: next }));
                        const inputClass =
                          "w-full rounded-xl border border-line bg-canvas/70 px-2.5 text-[11.5px] font-semibold text-ink outline-none transition placeholder:font-medium placeholder:text-ink-faint focus:border-peach/70 focus-visible:ring-2 focus-visible:ring-peach/20";

                        return (
                          <label key={key} className="block">
                            <span className="mb-1 flex items-baseline justify-between gap-2">
                              <span className="font-mono text-[10.5px] font-bold text-ink">
                                {key}
                                {required ? (
                                  <span className="text-peach-deep"> *</span>
                                ) : (
                                  <span className="font-sans text-[9px] font-semibold text-ink-faint">
                                    {" "}
                                    optional
                                  </span>
                                )}
                              </span>
                              <span className="font-mono text-[9px] text-ink-faint">{type}</span>
                            </span>
                            {prop.enum ? (
                              <select
                                value={value}
                                onChange={(event) => setValue(event.target.value)}
                                aria-label={key}
                                className={cn(inputClass, "h-9 pl-2.5 pr-6")}
                              >
                                <option value="">{required ? "Choose…" : "Default"}</option>
                                {prop.enum.map((option) => (
                                  <option key={String(option)} value={String(option)}>
                                    {String(option)}
                                  </option>
                                ))}
                              </select>
                            ) : type === "boolean" ? (
                              <button
                                type="button"
                                role="switch"
                                aria-checked={value === "true"}
                                aria-label={key}
                                onClick={() => setValue(value === "true" ? "false" : "true")}
                                className={cn(
                                  "flex h-9 w-full items-center justify-between rounded-xl border px-2.5 text-[11px] font-bold transition",
                                  value === "true"
                                    ? "border-peach/60 bg-peach-soft text-ink"
                                    : "border-line bg-canvas/70 text-ink-muted",
                                )}
                              >
                                {value === "true" ? "Enabled" : "Disabled"}
                                <span
                                  className={cn(
                                    "h-4 w-7 rounded-full p-0.5 transition",
                                    value === "true" ? "bg-solid" : "bg-line-strong",
                                  )}
                                >
                                  <span
                                    className={cn(
                                      "block h-3 w-3 rounded-full bg-surface transition-transform",
                                      value === "true" && "translate-x-3",
                                    )}
                                  />
                                </span>
                              </button>
                            ) : type === "array" || type === "object" ? (
                              <textarea
                                value={value}
                                onChange={(event) => setValue(event.target.value)}
                                aria-label={key}
                                rows={3}
                                placeholder={type === "array" ? "[]" : "{}"}
                                className={cn(inputClass, "min-h-[68px] resize-y py-2 font-mono text-[10.5px]")}
                              />
                            ) : LONG_TEXT_KEYS.test(key) || (prop.description?.length ?? 0) > 90 ? (
                              <textarea
                                value={value}
                                onChange={(event) => setValue(event.target.value)}
                                aria-label={key}
                                rows={3}
                                placeholder={prop.description ?? key}
                                className={cn(inputClass, "min-h-[76px] resize-y py-2 leading-relaxed")}
                              />
                            ) : (
                              <input
                                type={type === "integer" || type === "number" ? "number" : "text"}
                                value={value}
                                onChange={(event) => setValue(event.target.value)}
                                aria-label={key}
                                placeholder={prop.description ?? key}
                                step={type === "integer" ? 1 : undefined}
                                min={prop.minimum}
                                max={prop.maximum}
                                className={cn(inputClass, "h-9")}
                              />
                            )}
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="rounded-xl border border-dashed border-line px-3 py-2.5 text-[10.5px] font-medium text-ink-muted">
                      This tool takes no arguments.
                    </p>
                  )}

                  {formError ? (
                    <p className="text-[10.5px] font-semibold text-bad" role="alert">
                      {formError}
                    </p>
                  ) : null}
                  {runError ? (
                    <p className="text-[10.5px] font-semibold text-bad" role="alert">
                      {runError}
                    </p>
                  ) : null}

                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[9.5px] font-semibold leading-snug text-ink-faint">
                      {selectedTool.risk === "high" || selectedTool.risk === "critical"
                        ? "High-risk: you'll be asked to approve before it runs."
                        : (agentOptions.find((agent) => agent.id === runnerAgent)?.tools.includes(
                            selectedTool.name,
                          ) ?? true)
                          ? "Runs immediately if the agent is permitted."
                          : "This agent profile is not permitted to call this tool."}
                    </p>
                    <button
                      type="submit"
                      disabled={running}
                      className="flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50"
                    >
                      {running ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : (
                        <Play size={12} strokeWidth={2.5} />
                      )}
                      {running ? "Running…" : "Run"}
                    </button>
                  </div>
                </form>
              ) : (
                <p className="mt-3 text-[11px] font-medium text-ink-muted">
                  Select a tool from the catalog to configure it.
                </p>
              )}
            </section>

            {/* Pending approval */}
            {pendingApproval ? (
              <section className="rounded-[22px] border border-warn/35 bg-surface p-4 shadow-card">
                <div className="flex items-start gap-2.5">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-warn/15 text-warn">
                    <ShieldAlert size={16} strokeWidth={2.2} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <h2 className="text-[13px] font-extrabold text-ink">
                      Approval required before running
                    </h2>
                    <p className="mt-0.5 text-[10.5px] font-medium leading-relaxed text-ink-muted">
                      {pendingApproval.summary || pendingApproval.reason}
                    </p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-[11px] font-bold text-ink">
                    {pendingApproval.tool_name}
                  </span>
                  <RiskBadge risk={pendingApproval.risk} />
                  <span className="rounded-full bg-subtle px-2 py-0.5 text-[9px] font-bold text-ink-muted">
                    {pendingApproval.agent}
                  </span>
                </div>
                {pendingApproval.reason ? (
                  <p className="mt-2 rounded-xl border border-line bg-canvas/70 px-3 py-2 text-[10.5px] font-medium leading-relaxed text-ink-soft">
                    {pendingApproval.reason}
                  </p>
                ) : null}
                <div className="mt-2">
                  <JsonBlock value={pendingApproval.arguments} className="max-h-[180px]" />
                </div>
                <input
                  type="text"
                  value={decisionReason}
                  onChange={(event) => setDecisionReason(event.target.value)}
                  placeholder="Optional note for the audit log…"
                  aria-label="Approval note"
                  className="mt-2.5 h-9 w-full rounded-xl border border-line bg-canvas/70 px-2.5 text-[11px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint focus:border-peach/70 focus-visible:ring-2 focus-visible:ring-peach/20"
                />
                {decisionError ? (
                  <p className="mt-2 text-[10.5px] font-semibold text-bad" role="alert">
                    {decisionError}
                  </p>
                ) : null}
                <div className="mt-3 flex items-center gap-2">
                  <button
                    type="button"
                    disabled={deciding}
                    onClick={() => void decide("reject")}
                    className="flex h-9 flex-1 items-center justify-center gap-1.5 rounded-full border border-line bg-surface text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-[0.98] disabled:opacity-50"
                  >
                    <XCircle size={13} strokeWidth={2.3} />
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={deciding}
                    onClick={() => void decide("approve")}
                    className="flex h-9 flex-1 items-center justify-center gap-1.5 rounded-full bg-solid text-[11px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98] disabled:opacity-50"
                  >
                    {deciding ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <CheckCircle2 size={13} strokeWidth={2.3} />
                    )}
                    Approve & run
                  </button>
                </div>
              </section>
            ) : null}

            {/* Outcome note */}
            {approvalOutcome ? (
              <div
                className={cn(
                  "rounded-2xl border px-3.5 py-2.5 text-[11px] font-bold",
                  approvalOutcome.decision === "approve"
                    ? "border-good/25 bg-good/[0.07] text-good"
                    : "border-line bg-surface/80 text-ink-muted",
                )}
                role="status"
              >
                {approvalOutcome.note}
              </div>
            ) : null}

            {/* Result */}
            {result && result.status !== "approval_required" ? (
              <section className="rounded-[22px] border border-line bg-surface p-4 shadow-card">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-[12.5px] font-extrabold text-ink">Result</h2>
                  <RunStatusPill status={result.status === "ok" ? "ok" : result.status} />
                  {result.metadata?.execution_time_ms !== undefined ? (
                    <span className="text-[9.5px] font-bold text-ink-faint">
                      {result.metadata.execution_time_ms} ms
                    </span>
                  ) : null}
                </div>
                {result.error ? (
                  <div className="mt-2.5 rounded-xl border border-bad/25 bg-bad/[0.06] px-3 py-2">
                    <p className="font-mono text-[10px] font-bold text-bad">
                      {result.error.code}
                    </p>
                    <p className="mt-0.5 text-[11px] font-semibold leading-relaxed text-ink">
                      {result.error.message}
                    </p>
                  </div>
                ) : null}
                {result.result !== undefined && result.result !== null ? (
                  <div className="mt-2.5">
                    <JsonBlock value={result.result} />
                  </div>
                ) : null}
                {result.metadata?.truncated ? (
                  <p className="mt-2 text-[9.5px] font-semibold text-warn">
                    Output was truncated by the runtime.
                  </p>
                ) : null}
              </section>
            ) : null}

          </div>
        </div>
      </div>
    </div>
  );
}

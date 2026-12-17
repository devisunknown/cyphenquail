import { useNavigate } from "react-router";
import {
  Code2,
  FileCode2,
  FileText,
  FlaskConical,
  FolderKanban,
  FolderTree,
  Package,
  Play,
  RefreshCw,
  Rocket,
  ShieldCheck,
} from "lucide-react";
import type { ReactNode } from "react";
import { PageHeader } from "../components/PageHeader";
import { Chip } from "../components/StatusBits";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";

function Card({
  title,
  icon: Icon,
  children,
  className,
}: {
  title: string;
  icon: typeof FolderKanban;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cn(
        "rounded-[22px] border border-line bg-surface/85 p-4 shadow-card",
        className,
      )}
    >
      <div className="mb-2.5 flex items-center gap-2">
        <span className="grid h-7 w-7 place-items-center rounded-lg bg-peach-soft text-ink">
          <Icon size={13} strokeWidth={2.2} />
        </span>
        <h2 className="text-[10px] font-extrabold uppercase tracking-[0.13em] text-ink-muted">
          {title}
        </h2>
      </div>
      {children}
    </section>
  );
}

export function ProjectsPage() {
  const navigate = useNavigate();
  const { runtimeInfo, runtimeError, runtimeLoading, refreshRuntime } = useApp();
  const workspace = runtimeInfo?.workspace;

  const languages = Object.entries(workspace?.languages ?? {}).sort(
    (a, b) => b[1] - a[1],
  );
  const totalLanguageFiles = languages.reduce((sum, [, count]) => sum + count, 0);
  const maxLanguageCount = languages[0]?.[1] ?? 1;

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[980px] px-1 pb-8 pt-1">
        <PageHeader
          title="Projects"
          subtitle="The workspace this runtime is allowed to inspect and modify. Everything here comes from a live scan of the local folder — nothing is simulated."
          actions={
            <button
              type="button"
              onClick={() => void refreshRuntime()}
              className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
            >
              <RefreshCw
                size={12}
                strokeWidth={2.4}
                className={cn(runtimeLoading && "animate-spin")}
              />
              Rescan
            </button>
          }
        />

        {runtimeError ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-bad/25 bg-bad/[0.06] px-4 py-3">
            <p className="text-[11.5px] font-semibold text-bad">
              Could not read workspace information: {runtimeError}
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

        {!workspace ? (
          runtimeLoading ? (
            <div className="flex flex-col gap-3">
              <div className="h-[150px] animate-pulse rounded-[22px] border border-line bg-surface/60" />
              <div className="grid gap-3 md:grid-cols-2">
                <div className="h-[190px] animate-pulse rounded-[22px] border border-line bg-surface/60" />
                <div className="h-[190px] animate-pulse rounded-[22px] border border-line bg-surface/60" />
              </div>
            </div>
          ) : (
            <div className="rounded-[22px] border border-dashed border-line bg-surface/60 px-6 py-12 text-center">
              <FolderKanban size={24} strokeWidth={1.8} className="mx-auto text-ink-faint" />
              <p className="mt-3 text-[13px] font-extrabold text-ink">
                No workspace loaded
              </p>
              <p className="mt-1 text-[11px] font-medium text-ink-muted">
                Start the backend from the project folder to expose it here.
              </p>
            </div>
          )
        ) : (
          <div className="flex flex-col gap-3">
            {/* Overview */}
            <section className="rounded-[24px] border border-line bg-surface p-4 shadow-card sm:p-5">
              <div className="flex flex-wrap items-start gap-3.5">
                <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-peach-soft text-ink">
                  <FolderKanban size={22} strokeWidth={1.9} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="truncate font-display text-[24px] leading-tight text-ink">
                      {workspace.name}
                    </h2>
                    <span className="rounded-full bg-peach-soft px-2 py-0.5 text-[8.5px] font-extrabold uppercase tracking-[0.1em] text-ink">
                      {workspace.project_type ?? "Project"}
                    </span>
                    {workspace.is_git_repo ? (
                      <span className="rounded-full border border-line bg-canvas/70 px-2 py-0.5 text-[8.5px] font-bold text-ink-muted">
                        git repository
                      </span>
                    ) : null}
                  </div>
                  <p
                    className="mt-1 break-all font-mono text-[10.5px] font-semibold text-ink-faint"
                    title={workspace.root}
                  >
                    {workspace.root}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <Chip>{workspace.file_count ?? 0} files scanned</Chip>
                    {workspace.package_manager ? (
                      <Chip title="Detected package manager">
                        <Package size={10} strokeWidth={2.2} />
                        {workspace.package_manager}
                      </Chip>
                    ) : null}
                    {runtimeInfo ? (
                      <>
                        <Chip>{runtimeInfo.tool_count} tools</Chip>
                        <Chip>{runtimeInfo.agents.length} agents</Chip>
                      </>
                    ) : null}
                  </div>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => navigate("/agents")}
                    className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
                  >
                    <Play size={12} strokeWidth={2.5} />
                    Run an agent
                  </button>
                  <button
                    type="button"
                    onClick={() => navigate("/tools")}
                    className="flex h-9 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-[11px] font-bold text-ink-muted transition hover:bg-subtle hover:text-ink active:scale-95"
                  >
                    Browse tools
                  </button>
                </div>
              </div>

              {workspace.allowed_roots?.length ? (
                <div className="mt-4 rounded-xl border border-line bg-canvas/60 px-3 py-2.5">
                  <div className="flex items-center gap-1.5">
                    <ShieldCheck size={12} strokeWidth={2.2} className="text-ink-faint" />
                    <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                      Allowed roots — tools cannot touch anything outside these folders
                    </p>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {workspace.allowed_roots.map((root) => (
                      <code
                        key={root}
                        className="break-all rounded-lg border border-line bg-surface px-2 py-1 font-mono text-[9.5px] font-semibold text-ink-soft"
                      >
                        {root}
                      </code>
                    ))}
                  </div>
                </div>
              ) : null}
            </section>

            <div className="grid items-start gap-3 md:grid-cols-2">
              {/* Languages */}
              <Card title="Languages" icon={Code2}>
                {languages.length === 0 ? (
                  <p className="text-[11px] font-medium text-ink-faint">
                    No source files were detected.
                  </p>
                ) : (
                  <div className="flex flex-col gap-1.5">
                    {languages.map(([language, count]) => (
                      <div key={language} className="flex items-center gap-2.5">
                        <span className="w-[86px] shrink-0 truncate text-[11px] font-bold text-ink-soft">
                          {language}
                        </span>
                        <div className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-subtle">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-peach to-peach-deep"
                            style={{
                              width: `${Math.max(5, Math.round((count / maxLanguageCount) * 100))}%`,
                            }}
                          />
                        </div>
                        <span className="w-8 shrink-0 text-right text-[10px] font-bold tabular-nums text-ink-faint">
                          {count}
                        </span>
                      </div>
                    ))}
                    <p className="mt-1 text-[9.5px] font-semibold text-ink-faint">
                      {totalLanguageFiles} recognised source and config files
                    </p>
                  </div>
                )}
              </Card>

              {/* Frameworks */}
              <Card title="Frameworks & tooling" icon={Rocket}>
                {workspace.frameworks && workspace.frameworks.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {workspace.frameworks.map((framework) => (
                      <span
                        key={framework}
                        className="rounded-full border border-line bg-canvas/70 px-2.5 py-1 text-[10px] font-bold text-ink-soft"
                      >
                        {framework}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] font-medium text-ink-faint">
                    No frameworks detected from dependency files.
                  </p>
                )}
                {workspace.test_directories && workspace.test_directories.length > 0 ? (
                  <div className="mt-3.5">
                    <div className="mb-1.5 flex items-center gap-1.5">
                      <FlaskConical size={11} strokeWidth={2.2} className="text-ink-faint" />
                      <p className="text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                        Test directories
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {workspace.test_directories.map((dir) => (
                        <code
                          key={dir}
                          className="rounded-lg border border-line bg-canvas/70 px-2 py-1 font-mono text-[9.5px] font-semibold text-ink-soft"
                        >
                          {dir}
                        </code>
                      ))}
                    </div>
                  </div>
                ) : null}
              </Card>

              {/* Entrypoints */}
              <Card title="Entrypoints" icon={Play}>
                {workspace.entrypoints && workspace.entrypoints.length > 0 ? (
                  <ul className="flex flex-col gap-1">
                    {workspace.entrypoints.map((entry) => (
                      <li
                        key={entry}
                        className="flex items-center gap-2 rounded-lg border border-line bg-canvas/60 px-2.5 py-1.5"
                      >
                        <FileCode2 size={11} strokeWidth={2.2} className="shrink-0 text-ink-faint" />
                        <code className="min-w-0 flex-1 break-all font-mono text-[10px] font-semibold text-ink-soft">
                          {entry}
                        </code>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[11px] font-medium text-ink-faint">
                    No entrypoints detected.
                  </p>
                )}
              </Card>

              {/* Files & config */}
              <Card title="Dependencies & config" icon={FileText}>
                {workspace.dependency_files && workspace.dependency_files.length > 0 ? (
                  <>
                    <p className="mb-1.5 text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                      Dependency manifests
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {workspace.dependency_files.map((file) => (
                        <code
                          key={file}
                          className="break-all rounded-lg border border-line bg-canvas/70 px-2 py-1 font-mono text-[9.5px] font-semibold text-ink-soft"
                        >
                          {file}
                        </code>
                      ))}
                    </div>
                  </>
                ) : null}
                {workspace.config_files && workspace.config_files.length > 0 ? (
                  <>
                    <p className="mb-1.5 mt-3.5 text-[8.5px] font-extrabold uppercase tracking-[0.12em] text-ink-faint">
                      Config files
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {workspace.config_files.map((file) => (
                        <code
                          key={file}
                          className="break-all rounded-lg border border-line bg-canvas/60 px-2 py-1 font-mono text-[9.5px] font-semibold text-ink-muted"
                        >
                          {file}
                        </code>
                      ))}
                    </div>
                  </>
                ) : null}
                {!workspace.dependency_files?.length && !workspace.config_files?.length ? (
                  <p className="text-[11px] font-medium text-ink-faint">
                    No dependency or config files found.
                  </p>
                ) : null}
              </Card>
            </div>

            {/* Top level */}
            <Card title="Top-level workspace" icon={FolderTree}>
              {workspace.top_level && workspace.top_level.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {workspace.top_level.map((entry) => (
                    <span
                      key={entry}
                      className="rounded-lg border border-line bg-canvas/60 px-2 py-1 font-mono text-[10px] font-semibold text-ink-soft"
                    >
                      {entry}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="text-[11px] font-medium text-ink-faint">
                  Workspace folder is empty.
                </p>
              )}
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}

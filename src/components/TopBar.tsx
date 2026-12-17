import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router";
import { Bot, MessageSquare, Moon, Search, Sun, Wrench } from "lucide-react";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";
import { IconButton } from "./IconButton";

const TITLES: Array<{ match: (path: string) => boolean; title: string; sub: string }> = [
  { match: (p) => p === "/", title: "Home", sub: "Chat" },
  { match: (p) => p.startsWith("/chats"), title: "Chats", sub: "Library" },
  { match: (p) => p.startsWith("/projects"), title: "Projects", sub: "Workspace" },
  { match: (p) => p.startsWith("/tasks"), title: "Tasks", sub: "Agent runs" },
  { match: (p) => p.startsWith("/agents"), title: "Agents", sub: "Runtime" },
  { match: (p) => p.startsWith("/tools"), title: "Tools", sub: "Runtime" },
  { match: (p) => p.startsWith("/models"), title: "Models", sub: "Ollama" },
  { match: (p) => p.startsWith("/memory"), title: "Memory", sub: "Local notes" },
  { match: (p) => p.startsWith("/settings"), title: "Settings", sub: "Preferences" },
];

const MODES = [
  { to: "/", label: "Chat", icon: MessageSquare, active: (p: string) => p === "/" || p.startsWith("/chats") },
  { to: "/agents", label: "Agents", icon: Bot, active: (p: string) => p.startsWith("/agents") || p.startsWith("/tasks") },
  { to: "/tools", label: "Tools", icon: Wrench, active: (p: string) => p.startsWith("/tools") },
];

export function TopBar() {
  const navigate = useNavigate();
  const location = useLocation();
  const {
    searchQuery,
    setSearchQuery,
    searchFocusTick,
    resolvedTheme,
    setTheme,
    runtimeInfo,
  } = useApp();
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (searchFocusTick === 0) return;
    const input = searchRef.current;
    if (!input) return;
    input.focus();
    input.select();
  }, [searchFocusTick]);

  const meta =
    TITLES.find((entry) => entry.match(location.pathname)) ?? TITLES[0];

  const toggleTheme = () => {
    setTheme(resolvedTheme === "dark" ? "light" : "dark");
  };

  return (
    <header className="flex h-16 shrink-0 items-center gap-3 px-5 lg:px-8">
      <div className="flex min-w-0 items-center gap-2.5">
        <span className="text-[13px] font-extrabold tracking-[-0.01em] text-ink">
          {meta.title}
        </span>
        <span className="hidden h-3.5 w-px bg-line-strong sm:block" aria-hidden="true" />
        <span className="hidden truncate text-[11.5px] font-semibold text-ink-faint sm:block">
          {meta.sub}
          {runtimeInfo?.workspace?.name ? ` · ${runtimeInfo.workspace.name}` : ""}
        </span>
      </div>

      <nav
        aria-label="Workspace modes"
        className="mx-auto hidden items-center gap-0.5 rounded-full border border-line bg-surface/80 p-1 shadow-[0_1px_2px_rgba(96,64,42,0.05)] backdrop-blur-sm md:flex"
      >
        {MODES.map((mode) => {
          const Icon = mode.icon;
          const active = mode.active(location.pathname);
          return (
            <button
              key={mode.to}
              type="button"
              onClick={() => navigate(mode.to)}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex h-7 items-center gap-1.5 rounded-full px-3.5 text-[11.5px] font-bold transition duration-200",
                active
                  ? "bg-solid text-solid-ink shadow-sm"
                  : "text-ink-muted hover:bg-subtle hover:text-ink",
              )}
            >
              <Icon size={12} strokeWidth={2.3} />
              {mode.label}
            </button>
          );
        })}
      </nav>

      <div className="ml-auto flex shrink-0 items-center gap-1.5 md:ml-0">
        <div
          role="search"
          className="hidden h-9 w-[190px] items-center rounded-full border border-line bg-surface/80 pl-3 pr-2 transition duration-200 focus-within:border-peach-deep/40 focus-within:bg-surface focus-within:ring-2 focus-within:ring-peach/20 lg:flex xl:w-[230px]"
        >
          <Search
            size={14}
            strokeWidth={2.1}
            className="shrink-0 text-ink-faint"
            aria-hidden="true"
          />
          <input
            ref={searchRef}
            type="text"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") navigate("/chats");
              if (event.key === "Escape") setSearchQuery("");
            }}
            placeholder="Search chats"
            aria-label="Search chats"
            className="h-full min-w-0 flex-1 bg-transparent px-2 text-[11.5px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
          />
          {searchQuery ? (
            <button
              type="button"
              onClick={() => setSearchQuery("")}
              aria-label="Clear search"
              className="shrink-0 rounded-full px-1.5 py-0.5 text-[9.5px] font-bold text-ink-faint transition hover:bg-subtle hover:text-ink"
            >
              Clear
            </button>
          ) : null}
        </div>
        <IconButton
          size="sm"
          variant="plain"
          label={resolvedTheme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          onClick={toggleTheme}
        >
          {resolvedTheme === "dark" ? (
            <Sun size={16} strokeWidth={2} />
          ) : (
            <Moon size={16} strokeWidth={2} />
          )}
        </IconButton>
      </div>
    </header>
  );
}

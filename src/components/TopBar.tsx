import { useNavigate } from "react-router";
import { History, Moon, Plus, Search, Settings, Sun } from "lucide-react";
import { useApp } from "../lib/app-context";
import { IconButton } from "./IconButton";

export function TopBar() {
  const navigate = useNavigate();
  const {
    searchQuery,
    setSearchQuery,
    newChat,
    resolvedTheme,
    setTheme,
  } = useApp();

  const startNewChat = () => {
    newChat();
    navigate("/");
  };

  const openSearchResults = () => {
    navigate("/chats");
  };

  const toggleTheme = () => {
    setTheme(resolvedTheme === "dark" ? "light" : "dark");
  };

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-canvas px-6 lg:px-8">
      <div
        role="search"
        className="flex h-9 min-w-0 flex-1 items-center rounded-full border border-line bg-surface pl-3.5 pr-1 transition duration-200 focus-within:border-ink/30 focus-within:ring-2 focus-within:ring-ink/5"
      >
        <Search
          size={15}
          strokeWidth={2.1}
          className="shrink-0 text-ink-faint"
          aria-hidden="true"
        />
        <input
          type="text"
          value={searchQuery}
          onChange={(event) => setSearchQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") openSearchResults();
            if (event.key === "Escape") setSearchQuery("");
          }}
          placeholder="Search chats"
          aria-label="Search chats"
          className="h-full min-w-0 flex-1 bg-transparent px-2.5 text-[12.5px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
        />
        {searchQuery ? (
          <button
            type="button"
            onClick={() => setSearchQuery("")}
            aria-label="Clear search"
            className="mr-1 shrink-0 rounded-full px-1.5 py-1 text-[10px] font-bold text-ink-faint transition hover:bg-subtle hover:text-ink"
          >
            Clear
          </button>
        ) : null}
        <button
          type="button"
          onClick={startNewChat}
          className="flex h-7 shrink-0 items-center gap-1.5 rounded-full bg-solid px-3 text-[11px] font-bold text-solid-ink transition duration-200 hover:opacity-90 active:scale-[0.97]"
        >
          <Plus size={13} strokeWidth={2.6} />
          New chat
        </button>
      </div>

      <div className="flex shrink-0 items-center gap-1">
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
        <IconButton label="Chat history" size="sm" variant="plain" onClick={() => navigate("/chats")}>
          <History size={16} strokeWidth={2} />
        </IconButton>
        <IconButton label="Settings" size="sm" variant="plain" onClick={() => navigate("/settings")}>
          <Settings size={16} strokeWidth={2} />
        </IconButton>

        <button
          type="button"
          onClick={() => navigate("/settings")}
          aria-label="Local profile — open settings"
          title="Local profile"
          className="ml-1 flex h-9 items-center gap-2 rounded-full border border-line bg-surface p-0.5 text-left transition hover:bg-subtle xl:pr-3"
        >
          <span
            aria-hidden="true"
            className="grid h-8 w-8 place-items-center rounded-full bg-subtle text-[12px] font-bold text-ink"
          >
            L
          </span>
          <span className="hidden min-w-0 flex-col xl:flex">
            <span className="truncate text-[11px] font-bold leading-tight text-ink">
              Local user
            </span>
            <span className="truncate text-[9.5px] font-medium leading-tight text-ink-faint">
              No account
            </span>
          </span>
        </button>
      </div>
    </header>
  );
}

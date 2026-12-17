import { useMemo } from "react";
import { NavLink, useNavigate } from "react-router";
import {
  Brain,
  FolderKanban,
  Home,
  ListTodo,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  Wrench,
  Bot,
  Boxes,
  type LucideIcon,
} from "lucide-react";
import { APP_NAME } from "../lib/constants";
import { useApp } from "../lib/app-context";
import { cn, truncate } from "../lib/format";
import { LogoMark } from "./LogoMark";
import { StatusCard } from "./StatusCard";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/chats", label: "Chats", icon: MessageSquare },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/tasks", label: "Tasks", icon: ListTodo },
  { to: "/agents", label: "Agents", icon: Bot },
  { to: "/tools", label: "Tools", icon: Wrench },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/memory", label: "Memory", icon: Brain },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar({
  collapsed,
  onToggleCollapse,
}: {
  collapsed: boolean;
  onToggleCollapse: () => void;
}) {
  const navigate = useNavigate();
  const {
    chats,
    activeChatId,
    openChat,
    newChat,
    pendingApprovals,
    requestSearchFocus,
  } = useApp();

  const recentChats = useMemo(
    () => [...chats].sort((a, b) => b.updatedAt - a.updatedAt).slice(0, 7),
    [chats],
  );

  const startChat = () => {
    newChat();
    navigate("/");
  };

  const goSearch = () => {
    navigate("/chats");
    requestSearchFocus();
  };

  const openRecent = (id: string) => {
    openChat(id);
    navigate("/");
  };

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col border-r border-line/80 bg-rail transition-[width] duration-200 ease-smooth",
        collapsed ? "w-[68px]" : "w-[236px]",
      )}
      aria-label="Primary"
    >
      {/* Brand / collapse control */}
      <div
        className={cn(
          "flex h-16 shrink-0 items-center",
          collapsed ? "flex-col justify-center gap-1.5 px-2" : "justify-between pl-4 pr-2.5",
        )}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          <LogoMark className="h-[30px] w-[30px]" />
          {collapsed ? null : (
            <span className="truncate text-[15px] font-extrabold tracking-[-0.02em] text-ink">
              {APP_NAME}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-ink-faint transition hover:bg-subtle hover:text-ink active:scale-95"
        >
          {collapsed ? (
            <PanelLeftOpen size={15} strokeWidth={2.1} />
          ) : (
            <PanelLeftClose size={15} strokeWidth={2.1} />
          )}
        </button>
      </div>

      {/* Primary actions */}
      <div className={cn("shrink-0 space-y-1", collapsed ? "px-2.5" : "px-3")}>
        <button
          type="button"
          onClick={startChat}
          aria-label="New chat"
          title="New chat"
          className={cn(
            "flex h-10 w-full items-center gap-2.5 rounded-xl bg-solid text-solid-ink shadow-sm transition duration-200 hover:opacity-90 active:scale-[0.98]",
            collapsed ? "justify-center px-0" : "px-3 text-[12.5px] font-bold",
          )}
        >
          <Plus size={16} strokeWidth={2.5} />
          {collapsed ? null : <span>New chat</span>}
        </button>
        <button
          type="button"
          onClick={goSearch}
          aria-label="Search chats"
          title="Search chats"
          className={cn(
            "flex h-9 w-full items-center gap-2.5 rounded-xl text-[12.5px] font-semibold text-ink-muted transition duration-200 hover:bg-surface/80 hover:text-ink",
            collapsed ? "justify-center px-0" : "px-3",
          )}
        >
          <Search size={15} strokeWidth={2.1} className="shrink-0" />
          {collapsed ? null : <span>Search</span>}
        </button>
      </div>

      {/* Navigation */}
      <nav
        className={cn(
          "mt-3 flex flex-col gap-0.5",
          collapsed ? "px-2.5" : "px-3",
        )}
      >
        {collapsed ? null : (
          <p className="mb-1 px-2 text-[9.5px] font-extrabold uppercase tracking-[0.14em] text-ink-faint">
            Workspace
          </p>
        )}
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const badge =
            item.to === "/agents" && pendingApprovals.length > 0
              ? pendingApprovals.length
              : null;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              title={collapsed ? item.label : undefined}
              aria-label={collapsed ? item.label : undefined}
              className={({ isActive }) =>
                cn(
                  "group relative flex h-9 shrink-0 items-center gap-2.5 rounded-xl text-[12.5px] transition duration-200",
                  collapsed ? "justify-center px-0" : "px-2.5",
                  isActive
                    ? "border border-line bg-surface font-bold text-ink shadow-[0_1px_2px_rgba(96,64,42,0.06)] dark:shadow-none"
                    : "border border-transparent font-semibold text-ink-muted hover:bg-surface/60 hover:text-ink",
                )
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    size={15}
                    strokeWidth={isActive ? 2.3 : 2}
                    className="shrink-0"
                  />
                  {collapsed ? null : <span className="truncate">{item.label}</span>}
                  {badge ? (
                    <span
                      className={cn(
                        "grid place-items-center rounded-full bg-peach text-[9.5px] font-extrabold text-[#3a2418]",
                        collapsed
                          ? "absolute right-1.5 top-1.5 h-2 w-2 min-w-0 p-0"
                          : "ml-auto h-[18px] min-w-[18px] px-1",
                      )}
                      title={`${badge} pending approval${badge === 1 ? "" : "s"}`}
                    >
                      {collapsed ? "" : badge}
                    </span>
                  ) : null}
                  {!collapsed && isActive && !badge ? (
                    <span className="ml-auto h-1.5 w-1.5 rounded-full bg-peach-deep" />
                  ) : null}
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* Recents */}
      {collapsed ? (
        <div className="min-h-0 flex-1" />
      ) : (
        <div className="mt-5 flex min-h-0 flex-1 flex-col px-3">
          <p className="mb-1.5 px-2 text-[9.5px] font-extrabold uppercase tracking-[0.14em] text-ink-faint">
            Recents
          </p>
          {recentChats.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line px-3 py-3 text-[11px] font-medium leading-relaxed text-ink-faint">
              Your conversations will appear here.
            </p>
          ) : (
            <div className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto pb-1 no-scrollbar">
              {recentChats.map((chat) => {
                const last = [...chat.messages]
                  .reverse()
                  .find((message) => message.role !== "system");
                const active = chat.id === activeChatId;
                return (
                  <button
                    key={chat.id}
                    type="button"
                    onClick={() => openRecent(chat.id)}
                    title={chat.title}
                    className={cn(
                      "group flex w-full shrink-0 flex-col gap-0.5 rounded-xl px-2.5 py-2 text-left transition duration-200",
                      active
                        ? "bg-surface shadow-[0_1px_2px_rgba(96,64,42,0.06)]"
                        : "hover:bg-surface/60",
                    )}
                  >
                    <span className="truncate text-[11.5px] font-bold leading-snug text-ink">
                      {chat.title}
                    </span>
                    <span className="truncate text-[10.5px] font-medium leading-snug text-ink-muted">
                      {last
                        ? truncate(last.content.replace(/\s+/g, " "), 52) ||
                          "Waiting for reply…"
                        : "No messages yet"}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Status footer */}
      <div className={cn("mt-2 shrink-0 border-t border-line/70 pt-2.5", collapsed ? "px-2.5 pb-3" : "px-3 pb-3")}>
        <StatusCard collapsed={collapsed} />
      </div>
    </aside>
  );
}

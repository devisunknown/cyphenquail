import { NavLink, useNavigate } from "react-router";
import {
  Brain,
  Boxes,
  ExternalLink,
  Info,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { APP_NAME, GITHUB_URL } from "../lib/constants";
import { useApp } from "../lib/app-context";
import { cn } from "../lib/format";
import { LogoMark } from "./LogoMark";
import { StatusCard } from "./StatusCard";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/chats", label: "Chats", icon: MessageSquare },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/memory", label: "Memory", icon: Brain },
  { to: "/tools", label: "Tools", icon: Wrench },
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
  const { activeModel, newChat } = useApp();

  const startChat = () => {
    newChat();
    navigate("/");
  };

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col border-r border-line bg-canvas transition-[width] duration-200 ease-smooth",
        collapsed ? "w-[64px]" : "w-[200px]",
      )}
      aria-label="Primary"
    >
      {/* Brand / collapse control */}
      <div
        className={cn(
          "flex h-14 shrink-0 items-center border-b border-line",
          collapsed ? "justify-between px-2" : "justify-between pl-4 pr-2",
        )}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          <LogoMark className="h-[26px] w-[26px]" />
          {collapsed ? null : (
            <span className="truncate text-[14px] font-bold tracking-tight text-ink">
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
          className="grid h-7 w-7 shrink-0 place-items-center rounded-[7px] text-ink-faint transition hover:bg-subtle hover:text-ink active:scale-95"
        >
          {collapsed ? (
            <PanelLeftOpen size={14} strokeWidth={2.1} />
          ) : (
            <PanelLeftClose size={14} strokeWidth={2.1} />
          )}
        </button>
      </div>

      {/* Primary action */}
      <button
        type="button"
        onClick={startChat}
        aria-label="New chat"
        title="New chat"
        className={cn(
          "mt-4 flex shrink-0 items-center justify-center gap-2 rounded-[8px] bg-solid text-solid-ink transition duration-200 hover:opacity-90 active:scale-[0.98]",
          collapsed ? "mx-auto h-9 w-9" : "mx-3 h-9 px-3 text-[12px] font-bold",
        )}
      >
        <Plus size={15} strokeWidth={2.4} />
        {collapsed ? null : <span>New chat</span>}
      </button>

      {/* Navigation */}
      <nav
        className={cn(
          "mt-6 flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto no-scrollbar",
          collapsed ? "px-2" : "px-3",
        )}
      >
        {collapsed ? null : (
          <p className="mb-1.5 px-2.5 text-[9.5px] font-bold uppercase tracking-[0.12em] text-ink-faint">
            Workspace
          </p>
        )}
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              title={collapsed ? item.label : undefined}
              aria-label={collapsed ? item.label : undefined}
              className={({ isActive }) =>
                cn(
                  "group flex h-9 shrink-0 items-center gap-2.5 rounded-[7px] px-2.5 text-[12.5px] transition duration-200",
                  collapsed && "justify-center px-0",
                  isActive
                    ? "bg-subtle font-bold text-ink"
                    : "font-semibold text-ink-muted hover:bg-subtle hover:text-ink",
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
                  {!collapsed && isActive ? (
                    <span className="ml-auto h-1 w-1 rounded-full bg-ink" />
                  ) : null}
                </>
              )}
            </NavLink>
          );
        })}

        <a
          href={GITHUB_URL}
          target="_blank"
          rel="noreferrer"
          title={collapsed ? `About ${APP_NAME} on GitHub` : "Opens the GitHub repository"}
          aria-label={collapsed ? `About ${APP_NAME} on GitHub` : undefined}
          className={cn(
            "group mt-1 flex h-9 shrink-0 items-center gap-2.5 rounded-[7px] px-2.5 text-[12.5px] font-semibold text-ink-muted transition duration-200 hover:bg-subtle hover:text-ink",
            collapsed && "justify-center px-0",
          )}
        >
          <Info size={15} strokeWidth={2} className="shrink-0" />
          {collapsed ? null : (
            <>
              <span className="truncate">About</span>
              <ExternalLink
                size={11}
                strokeWidth={2.2}
                className="ml-auto text-ink-faint"
              />
            </>
          )}
        </a>
      </nav>

      <div className={cn("mt-2 shrink-0", collapsed ? "px-2 pb-3" : "px-3 pb-3")}>
        <StatusCard collapsed={collapsed} />
        {collapsed ? null : (
          <p className="mt-2 px-1 text-center text-[9.5px] font-medium text-ink-faint">
            {activeModel ? "On-device · No account" : "Local · Open source"}
          </p>
        )}
      </div>
    </aside>
  );
}

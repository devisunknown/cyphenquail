import { useNavigate } from "react-router";
import { MessageSquare, Plus, Search, Trash2, X } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { IconButton } from "../components/IconButton";
import { useApp } from "../lib/app-context";
import { getPreset } from "../lib/presets";
import { relativeTime, truncate } from "../lib/format";

export function ChatsPage() {
  const navigate = useNavigate();
  const { chats, openChat, deleteChat, newChat, searchQuery, setSearchQuery } =
    useApp();

  const query = searchQuery.trim().toLowerCase();
  const visibleChats = [...chats]
    .filter((chat) => {
      if (!query) return true;
      return (
        chat.title.toLowerCase().includes(query) ||
        chat.messages.some((message) =>
          message.content.toLowerCase().includes(query),
        )
      );
    })
    .sort((a, b) => b.updatedAt - a.updatedAt);

  const startNewChat = () => {
    newChat();
    navigate("/");
  };

  const open = (id: string) => {
    openChat(id);
    navigate("/");
  };

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto w-full max-w-[900px] px-1 pb-8 pt-1">
        <PageHeader
          title="Chats"
          subtitle="Conversations stay on this machine. Nothing is synced, and nothing leaves your device."
          actions={
            <button
              type="button"
              onClick={startNewChat}
              className="flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
            >
              <Plus size={14} strokeWidth={2.6} />
              New chat
            </button>
          }
        />

        <div className="mb-3 flex items-center gap-2 rounded-2xl border border-line bg-surface/80 px-3.5 py-2.5">
          <Search size={14} strokeWidth={2.1} className="shrink-0 text-ink-faint" />
          <input
            type="text"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="Search chats by title or message…"
            aria-label="Filter chats"
            className="h-6 min-w-0 flex-1 bg-transparent text-[12px] font-semibold text-ink outline-none placeholder:font-medium placeholder:text-ink-faint"
          />
          {query ? (
            <>
              <span className="shrink-0 text-[10.5px] font-bold text-ink-faint">
                {visibleChats.length} {visibleChats.length === 1 ? "match" : "matches"}
              </span>
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                aria-label="Clear search filter"
                className="grid h-5 w-5 shrink-0 place-items-center rounded-full transition hover:bg-subtle hover:text-ink"
              >
                <X size={11} strokeWidth={2.6} />
              </button>
            </>
          ) : null}
        </div>

        {visibleChats.length === 0 ? (
          <div className="mt-2 flex flex-col items-center rounded-[22px] border border-line bg-surface/80 px-6 py-14 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-peach-soft text-ink">
              <MessageSquare size={22} strokeWidth={1.9} />
            </span>
            <h2 className="mt-4 text-[16px] font-extrabold text-ink">
              {query ? "No matching chats" : "No chats yet"}
            </h2>
            <p className="mt-1 max-w-[330px] text-[11.5px] font-medium leading-relaxed text-ink-muted">
              {query
                ? "Try a different search, or start a fresh conversation."
                : "Start a conversation and it will show up here for this session."}
            </p>
            <button
              type="button"
              onClick={startNewChat}
              className="mt-5 flex h-9 items-center gap-1.5 rounded-full bg-solid px-4 text-[11.5px] font-bold text-solid-ink transition hover:opacity-90 active:scale-[0.98]"
            >
              <Plus size={13} strokeWidth={2.6} />
              Start a chat
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {visibleChats.map((chat) => {
              const last = [...chat.messages]
                .reverse()
                .find((message) => message.role !== "system");
              return (
                <div
                  key={chat.id}
                  className="group flex items-center gap-2 rounded-2xl border border-line bg-surface/85 p-2 transition duration-200 hover:border-peach/60 hover:bg-surface hover:shadow-card"
                >
                  <button
                    type="button"
                    onClick={() => open(chat.id)}
                    className="flex min-w-0 flex-1 items-center gap-3 rounded-xl p-1.5 text-left"
                  >
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-peach-soft text-ink">
                      <MessageSquare size={16} strokeWidth={2} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span className="truncate text-[12.5px] font-bold text-ink">
                          {chat.title}
                        </span>
                        <span className="hidden shrink-0 rounded-full bg-subtle px-2 py-0.5 text-[8.5px] font-extrabold uppercase tracking-[0.08em] text-ink-muted sm:inline">
                          {getPreset(chat.presetId).label}
                        </span>
                      </span>
                      <span className="mt-0.5 block truncate text-[10.5px] font-medium text-ink-muted">
                        {last
                          ? truncate(last.content.replace(/\s+/g, " "), 96) || "Waiting for reply…"
                          : "Waiting for your first message"}
                      </span>
                    </span>
                  </button>

                  <div className="flex shrink-0 items-center gap-1.5 pr-1">
                    <span className="hidden rounded-full bg-subtle px-2 py-1 text-[9px] font-bold text-ink-muted md:inline">
                      {chat.messages.length}{" "}
                      {chat.messages.length === 1 ? "message" : "messages"}
                    </span>
                    <span className="w-[54px] text-right text-[9.5px] font-semibold text-ink-faint">
                      {relativeTime(chat.updatedAt)}
                    </span>
                    <IconButton
                      size="sm"
                      variant="plain"
                      label={`Delete chat: ${chat.title}`}
                      onClick={() => deleteChat(chat.id)}
                      className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                    >
                      <Trash2 size={13} strokeWidth={2.2} />
                    </IconButton>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

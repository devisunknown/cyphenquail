import { useEffect, useRef, useState } from "react";
import { Check, Copy, TriangleAlert } from "lucide-react";
import type { Chat } from "../lib/app-context";
import type { ChatMessage } from "../lib/api";
import { getPreset } from "../lib/presets";
import { cn } from "../lib/format";
import { LogoMark } from "./LogoMark";

function TypingDots() {
  return (
    <span className="inline-flex items-center gap-1 py-1" aria-label="Generating response">
      {[0, 1, 2].map((index) => (
        <span
          key={index}
          className="h-1.5 w-1.5 animate-bounce rounded-full bg-peach-deep/70"
          style={{ animationDelay: `${index * 130}ms`, animationDuration: "900ms" }}
        />
      ))}
    </span>
  );
}

/** Status shown while the model reasons, before the answer streams in. */
function ThinkingIndicator() {
  return (
    <span
      className="inline-flex items-center gap-2 py-0.5"
      role="status"
      aria-label="Thinking"
    >
      <span className="text-[12px] font-bold italic text-ink-muted">Thinking</span>
      <TypingDots />
    </span>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1600);
    return () => window.clearTimeout(timer);
  }, [copied]);

  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => setCopied(true));
      }}
      aria-label={copied ? "Copied" : "Copy response"}
      title={copied ? "Copied" : "Copy response"}
      className="mt-1.5 inline-flex h-6 items-center gap-1 rounded-full px-1.5 text-[9.5px] font-bold text-ink-faint opacity-0 transition hover:bg-subtle hover:text-ink focus-visible:opacity-100 group-hover:opacity-100"
    >
      {copied ? (
        <Check size={10} strokeWidth={3} />
      ) : (
        <Copy size={10} strokeWidth={2.4} />
      )}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function MessageRow({
  message,
  streaming,
}: {
  message: ChatMessage;
  streaming: boolean;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end animate-fade-in">
        <div className="max-w-[78%] whitespace-pre-wrap break-words rounded-[18px] rounded-br-[6px] bg-solid px-4 py-2.5 text-[13.5px] font-medium leading-[1.62] text-solid-ink shadow-[0_8px_20px_-14px_rgba(42,37,33,0.6)]">
          {message.content}
        </div>
      </div>
    );
  }

  // Some models leak reasoning tags into stored content; never render them.
  const content = message.content
    .replace(/<think(?:ing)?>[\s\S]*?<\/think(?:ing)?>/gi, "")
    .replace(/<\/?think(?:ing)?>/gi, "")
    .replace(/^\s+/, "");
  const empty = !content;
  const isThinking = streaming && Boolean(message.thinking) && empty;

  return (
    <div className="group flex gap-3 animate-fade-in">
      <LogoMark decorative className="mt-0.5 h-[26px] w-[26px] shrink-0 rounded-[8px]" />
      <div className="min-w-0 flex-1">
        <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[9.5px] font-bold uppercase tracking-[0.08em] text-ink-faint">
          <span>{message.model ?? "Local model"}</span>
          <span aria-hidden="true" className="text-ink-faint/50">
            ·
          </span>
          <span>{message.preset ? getPreset(message.preset).label : "Chat"}</span>
          <span aria-hidden="true" className="text-ink-faint/50">
            ·
          </span>
          <span>Local</span>
          {message.error ? (
            <>
              <span aria-hidden="true" className="text-ink-faint/50">
                ·
              </span>
              <span className="inline-flex items-center gap-1 text-bad">
                <TriangleAlert size={10} strokeWidth={2.4} />
                Error
              </span>
            </>
          ) : null}
        </div>
        <div
          className={cn(
            "w-fit max-w-full whitespace-pre-wrap break-words rounded-[18px] rounded-tl-[6px] border px-4 py-3 text-[13.5px] font-medium leading-[1.68]",
            message.error
              ? "border-bad/30 bg-bad/[0.07] text-ink"
              : "border-line bg-surface text-ink shadow-[0_10px_28px_-22px_rgba(96,64,42,0.4)]",
          )}
        >
          {empty && isThinking ? (
            <ThinkingIndicator />
          ) : empty && streaming ? (
            <TypingDots />
          ) : empty ? (
            <span className="text-ink-faint">No response</span>
          ) : (
            content
          )}
          {streaming && !empty ? (
            <span
              aria-hidden="true"
              className="ml-0.5 inline-block h-[13px] w-[2px] translate-y-[2px] animate-caret rounded-full bg-peach-deep"
            />
          ) : null}
        </div>
        {!empty && !streaming ? <CopyButton text={content} /> : null}
      </div>
    </div>
  );
}

export function ChatView({
  chat,
  isGenerating,
}: {
  chat: Chat;
  isGenerating: boolean;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lastMessage = chat.messages[chat.messages.length - 1];
  const visibleMessages = chat.messages.filter((message) => message.role !== "system");

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const frame = window.requestAnimationFrame(() => {
      element.scrollTop = element.scrollHeight;
    });
    return () => window.cancelAnimationFrame(frame);
  }, [chat.id, lastMessage?.content, visibleMessages.length]);

  return (
    <div
      ref={scrollRef}
      className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
      aria-label="Conversation"
    >
      <p role="status" className="sr-only">
        {isGenerating ? "Generating response" : ""}
      </p>
      <div className="mx-auto flex w-full max-w-[820px] flex-col gap-5 px-1 pb-5 pt-4">
        {visibleMessages.map((message) =>
          message.role === "assistant" ? (
            <MessageRow
              key={message.id}
              message={message}
              streaming={isGenerating && message.id === lastMessage?.id}
            />
          ) : (
            <MessageRow key={message.id} message={message} streaming={false} />
          ),
        )}
      </div>
    </div>
  );
}

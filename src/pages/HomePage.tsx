import { useApp } from "../lib/app-context";
import { ChatView } from "../components/ChatView";
import { Composer } from "../components/Composer";
import { Hero } from "../components/Hero";
import { ModelRow } from "../components/ModelRow";
import { PresetTabs } from "../components/PresetTabs";

export function HomePage() {
  const { activeChat, isGenerating, generatingChatId } = useApp();

  if (activeChat) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <ChatView
          chat={activeChat}
          isGenerating={isGenerating && generatingChatId === activeChat.id}
        />
        <div className="shrink-0 pt-2.5">
          <div className="mx-auto w-full max-w-[820px] px-1">
            <Composer variant="docked" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto no-scrollbar">
      <div className="mx-auto flex min-h-full w-full max-w-[840px] flex-col justify-center px-1 pb-3">
        <Hero />
        <div className="mt-4">
          <PresetTabs />
        </div>
        <div className="mt-4">
          <Composer />
        </div>
        <div className="mt-4">
          <ModelRow />
        </div>
      </div>
    </div>
  );
}

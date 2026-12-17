import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  getOllamaStatus,
  listModels,
  searchWeb,
  streamChat,
  webContextMessage,
  type ApiMessage,
  type ChatMessage,
  type OllamaModel,
  type OllamaStatus,
} from "./api";
import { DEFAULT_PRESET, getPreset, type PresetId } from "./presets";
import { titleFromMessage, uid } from "./format";
import {
  getStoredTheme,
  saveTheme,
  systemPrefersDark,
  type ResolvedTheme,
  type ThemeMode,
} from "./theme";

export interface Chat {
  id: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  presetId: PresetId;
  messages: ChatMessage[];
}

interface AppContextValue {
  /* Models */
  models: OllamaModel[];
  modelsLoading: boolean;
  activeModel: OllamaModel | null;
  setActiveModelName: (name: string) => void;
  addPulledModel: (model: OllamaModel) => void;

  /* Ollama */
  status: OllamaStatus | null;
  statusLoading: boolean;
  simulateOffline: boolean;
  setSimulateOffline: (value: boolean) => void;
  refreshStatus: () => Promise<void>;

  /* Chats */
  chats: Chat[];
  activeChat: Chat | null;
  activeChatId: string | null;
  activePreset: PresetId;
  setActivePreset: (preset: PresetId) => void;
  isGenerating: boolean;
  generatingChatId: string | null;
  newChat: () => void;
  openChat: (id: string) => void;
  deleteChat: (id: string) => void;
  clearChats: () => void;
  sendMessage: (content: string) => Promise<void>;
  stopGeneration: () => void;

  /* Web search (Firecrawl) */
  webSearchEnabled: boolean;
  setWebSearchEnabled: (value: boolean) => void;
  firecrawlKey: string;
  setFirecrawlKey: (value: string) => void;

  /* Global UI */
  searchQuery: string;
  setSearchQuery: (value: string) => void;
  pullModalOpen: boolean;
  openPullModal: () => void;
  closePullModal: () => void;

  /* Appearance */
  theme: ThemeMode;
  setTheme: (value: ThemeMode) => void;
  resolvedTheme: ResolvedTheme;
}

const AppContext = createContext<AppContextValue | null>(null);

const WEB_SEARCH_KEY = "cyphenquial.webSearch";
const FIRECRAWL_KEY_STORE = "cyphenquial.firecrawlKey";

function readStoredFlag(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "true";
  } catch {
    return false;
  }
}

function readStoredValue(key: string): string {
  try {
    return window.localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function storeValue(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* storage unavailable (private mode); keep in memory only */
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [models, setModels] = useState<OllamaModel[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [activeModel, setActiveModel] = useState<OllamaModel | null>(null);

  const [status, setStatus] = useState<OllamaStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [simulateOffline, setSimulateOffline] = useState(false);

  const [chats, setChats] = useState<Chat[]>([]);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [activePreset, setActivePreset] = useState<PresetId>(DEFAULT_PRESET);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatingChatId, setGeneratingChatId] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [pullModalOpen, setPullModalOpen] = useState(false);

  const [webSearchEnabled, setWebSearchEnabled] = useState(() =>
    readStoredFlag(WEB_SEARCH_KEY),
  );
  const [firecrawlKey, setFirecrawlKey] = useState(() =>
    readStoredValue(FIRECRAWL_KEY_STORE),
  );

  useEffect(() => {
    storeValue(WEB_SEARCH_KEY, String(webSearchEnabled));
  }, [webSearchEnabled]);

  useEffect(() => {
    storeValue(FIRECRAWL_KEY_STORE, firecrawlKey);
  }, [firecrawlKey]);

  const [theme, setTheme] = useState<ThemeMode>(() => getStoredTheme());
  const [systemDark, setSystemDark] = useState(() => systemPrefersDark());
  const resolvedTheme: ResolvedTheme =
    theme === "system" ? (systemDark ? "dark" : "light") : theme;

  const abortRef = useRef<AbortController | null>(null);

  /* Load installed models once. */
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const loaded = await listModels();
        if (cancelled) return;
        setModels(loaded);
        setActiveModel(
          (current) =>
            current ??
            loaded.find((model) => model.name === "qwen3:4b") ??
            loaded[0] ??
            null,
        );
      } finally {
        if (!cancelled) setModelsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const refreshStatus = useCallback(async () => {
    setStatusLoading(true);
    if (simulateOffline) {
      setStatus({
        running: false,
        baseUrl: "http://127.0.0.1:11434",
        checkedAt: Date.now(),
      });
      setStatusLoading(false);
      return;
    }
    try {
      const next = await getOllamaStatus();
      setStatus(next);
    } catch {
      setStatus({
        running: false,
        baseUrl: "http://127.0.0.1:11434",
        checkedAt: Date.now(),
      });
    } finally {
      setStatusLoading(false);
    }
  }, [simulateOffline]);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  const activeChat = useMemo(
    () => chats.find((chat) => chat.id === activeChatId) ?? null,
    [chats, activeChatId],
  );

  const setActiveModelName = useCallback(
    (name: string) => {
      const model = models.find((entry) => entry.name === name);
      if (model) setActiveModel(model);
    },
    [models],
  );

  const addPulledModel = useCallback((model: OllamaModel) => {
    setModels((prev) =>
      prev.some((entry) => entry.name === model.name) ? prev : [...prev, model],
    );
    setActiveModel(model);
  }, []);

  const newChat = useCallback(() => {
    abortRef.current?.abort();
    setActiveChatId(null);
    setActivePreset(DEFAULT_PRESET);
  }, []);

  const openChat = useCallback(
    (id: string) => {
      abortRef.current?.abort();
      setActiveChatId(id);
      const chat = chats.find((entry) => entry.id === id);
      if (chat) setActivePreset(chat.presetId);
    },
    [chats],
  );

  const deleteChat = useCallback((id: string) => {
    setChats((prev) => prev.filter((chat) => chat.id !== id));
    setActiveChatId((current) => (current === id ? null : current));
  }, []);

  const clearChats = useCallback(() => {
    abortRef.current?.abort();
    setChats([]);
    setActiveChatId(null);
  }, []);

  const sendMessage = useCallback(
    async (content: string) => {
      const text = content.trim();
      if (!text || isGenerating) return;

      const modelName = activeModel?.name ?? "qwen3:4b";
      const preset = getPreset(activePreset);
      const now = Date.now();

      const userMessage: ChatMessage = {
        id: uid(),
        role: "user",
        content: text,
        createdAt: now,
      };

      const existing = activeChat;
      const chatId = existing?.id ?? uid();
      const history: ChatMessage[] = [...(existing?.messages ?? []), userMessage];

      if (existing) {
        setChats((prev) =>
          prev.map((chat) =>
            chat.id === chatId
              ? {
                  ...chat,
                  messages: [...chat.messages, userMessage],
                  updatedAt: now,
                  presetId: activePreset,
                }
              : chat,
          ),
        );
      } else {
        setChats((prev) => [
          {
            id: chatId,
            title: titleFromMessage(text),
            createdAt: now,
            updatedAt: now,
            presetId: activePreset,
            messages: [userMessage],
          },
          ...prev,
        ]);
        setActiveChatId(chatId);
      }

      const assistantMessage: ChatMessage = {
        id: uid(),
        role: "assistant",
        content: "",
        createdAt: Date.now(),
        model: modelName,
        preset: activePreset,
      };

      setChats((prev) =>
        prev.map((chat) =>
          chat.id === chatId
            ? { ...chat, messages: [...chat.messages, assistantMessage] }
            : chat,
        ),
      );

      const controller = new AbortController();
      abortRef.current = controller;
      setIsGenerating(true);
      setGeneratingChatId(chatId);

      const apiMessages: ApiMessage[] = [
        { role: "system", content: preset.systemPrompt },
      ];

      // Web search (Firecrawl): pull live results into the context first.
      if (webSearchEnabled) {
        try {
          const results = await searchWeb(
            text,
            firecrawlKey.trim() || undefined,
            controller.signal,
          );
          if (results.length > 0) {
            apiMessages.push({
              role: "system",
              content: webContextMessage(text, results),
            });
          }
        } catch (error) {
          // Search is best-effort; surface the reason inside the reply instead
          // of silently answering without context.
          const detail =
            error instanceof DOMException && error.name === "AbortError"
              ? null
              : error instanceof Error
                ? error.message
                : String(error);
          if (detail) {
            apiMessages.push({
              role: "system",
              content: `Web search failed and was skipped. Reason: ${detail}`,
            });
          }
        }
      }

      apiMessages.push(
        ...history.map(({ role, content: messageContent }) => ({
          role,
          content: messageContent,
        })),
      );

      const patchMessage = (patch: Partial<ChatMessage>) => {
        setChats((prev) =>
          prev.map((chat) =>
            chat.id === chatId
              ? {
                  ...chat,
                  messages: chat.messages.map((message) =>
                    message.id === assistantMessage.id
                      ? { ...message, ...patch }
                      : message,
                  ),
                }
              : chat,
          ),
        );
      };

      const appendToken = (token: string) => {
        setChats((prev) =>
          prev.map((chat) =>
            chat.id === chatId
              ? {
                  ...chat,
                  messages: chat.messages.map((message) =>
                    message.id === assistantMessage.id
                      ? { ...message, content: message.content + token }
                      : message,
                  ),
                }
              : chat,
          ),
        );
      };

      let markedThinking = false;
      try {
        for await (const event of streamChat(apiMessages, modelName, {
          signal: controller.signal,
          presetId: activePreset,
          temperature: 0.7,
        })) {
          if (event.type === "thinking") {
            if (!markedThinking) {
              markedThinking = true;
              patchMessage({ thinking: true });
            }
          } else {
            if (markedThinking) {
              markedThinking = false;
              patchMessage({ thinking: false });
            }
            appendToken(event.text);
          }
        }
      } catch (error) {
        const aborted =
          error instanceof DOMException && error.name === "AbortError";
        if (!aborted) {
          setChats((prev) =>
            prev.map((chat) =>
              chat.id === chatId
                ? {
                    ...chat,
                    messages: chat.messages.map((message) =>
                      message.id === assistantMessage.id
                        ? {
                            ...message,
                            error: true,
                            content:
                              message.content ||
                              "The local model stopped responding. Check that Ollama is running and try again.",
                          }
                        : message,
                    ),
                  }
                : chat,
            ),
          );
        }
      } finally {
        setIsGenerating(false);
        setGeneratingChatId(null);
        abortRef.current = null;
      }
    },
    [activeChat, activeModel, activePreset, isGenerating, webSearchEnabled, firecrawlKey],
  );

  const stopGeneration = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event: MediaQueryListEvent) => setSystemDark(event.matches);
    setSystemDark(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", resolvedTheme === "dark");
    document.documentElement.style.colorScheme = resolvedTheme;
    saveTheme(theme);
  }, [theme, resolvedTheme]);

  const value: AppContextValue = {
    models,
    modelsLoading,
    activeModel,
    setActiveModelName,
    addPulledModel,
    status,
    statusLoading,
    simulateOffline,
    setSimulateOffline,
    refreshStatus,
    chats,
    activeChat,
    activeChatId,
    activePreset,
    setActivePreset,
    isGenerating,
    generatingChatId,
    newChat,
    openChat,
    deleteChat,
    clearChats,
    sendMessage,
    stopGeneration,
    webSearchEnabled,
    setWebSearchEnabled,
    firecrawlKey,
    setFirecrawlKey,
    searchQuery,
    setSearchQuery,
    pullModalOpen,
    openPullModal: () => setPullModalOpen(true),
    closePullModal: () => setPullModalOpen(false),
    theme,
    setTheme,
    resolvedTheme,
  };

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error("useApp must be used inside <AppProvider>");
  }
  return context;
}

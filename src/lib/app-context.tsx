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
  getRuntimeInfo,
  listApprovals,
  listModels,
  pullModel,
  searchWeb,
  streamChat,
  webContextMessage,
  type ApiMessage,
  type ApprovalRecord,
  type ChatMessage,
  type OllamaModel,
  type OllamaStatus,
  type PullProgress,
  type RuntimeInfo,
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

export interface MemoryItem {
  id: string;
  content: string;
  source: string;
  createdAt: number;
}

export interface PullState {
  name: string;
  phase: "pulling" | "done" | "error";
  progress: PullProgress | null;
  error: string;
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

  /* Runtime */
  runtimeInfo: RuntimeInfo | null;
  runtimeError: string | null;
  runtimeLoading: boolean;
  refreshRuntime: () => Promise<void>;
  pendingApprovals: ApprovalRecord[];
  refreshApprovals: () => Promise<void>;

  /* Chats */
  chats: Chat[];
  activeChat: Chat | null;
  activeChatId: string | null;
  activePreset: PresetId;
  setActivePreset: (preset: PresetId) => void;
  defaultPreset: PresetId;
  setDefaultPreset: (preset: PresetId) => void;
  streamResponses: boolean;
  setStreamResponses: (value: boolean) => void;
  isGenerating: boolean;
  generatingChatId: string | null;
  newChat: () => void;
  openChat: (id: string) => void;
  deleteChat: (id: string) => void;
  clearChats: () => void;
  sendMessage: (content: string) => Promise<void>;
  stopGeneration: () => void;

  /* Memory */
  memories: MemoryItem[];
  addMemory: (content: string) => void;
  deleteMemory: (id: string) => void;

  /* Composer draft (used by quick-start cards) */
  draftPrompt: string;
  setDraftPrompt: (value: string) => void;

  /* Web search (Firecrawl) */
  webSearchEnabled: boolean;
  setWebSearchEnabled: (value: boolean) => void;
  firecrawlKey: string;
  setFirecrawlKey: (value: string) => void;

  /* Model pulls (survive closing the modal) */
  pull: PullState | null;
  startPull: (name: string) => Promise<void>;
  cancelPull: () => void;
  dismissPull: () => void;

  /* Global UI */
  searchQuery: string;
  setSearchQuery: (value: string) => void;
  searchFocusTick: number;
  requestSearchFocus: () => void;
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
const ACTIVE_MODEL_KEY = "cyphenquial.activeModel";
const DEFAULT_PRESET_KEY = "cyphenquial.defaultPreset";
const STREAM_KEY = "cyphenquial.streamResponses";
const MEMORIES_KEY = "cyphenquial.memories";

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

function readStoredFlag(key: string, fallback: boolean): boolean {
  const raw = readStoredValue(key);
  if (raw === "true") return true;
  if (raw === "false") return false;
  return fallback;
}

function readStoredPreset(): PresetId {
  const raw = readStoredValue(DEFAULT_PRESET_KEY);
  return raw === "chat" ||
    raw === "tasks" ||
    raw === "design" ||
    raw === "code" ||
    raw === "research" ||
    raw === "writing"
    ? raw
    : DEFAULT_PRESET;
}

function readStoredMemories(): MemoryItem[] {
  const raw = readStoredValue(MEMORIES_KEY);
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is MemoryItem =>
          Boolean(item) &&
          typeof item.id === "string" &&
          typeof item.content === "string" &&
          typeof item.createdAt === "number",
      )
      .map((item) => ({
        id: item.id,
        content: item.content,
        source: typeof item.source === "string" ? item.source : "Manual",
        createdAt: item.createdAt,
      }));
  } catch {
    return [];
  }
}

function memorySystemPrompt(memories: MemoryItem[]): string {
  const lines = memories
    .slice(0, 24)
    .map((memory) => `- ${memory.content.replace(/\s+/g, " ").trim()}`)
    .join("\n");
  return [
    "The user keeps a small local notebook of facts and preferences about themselves. Use it when relevant, never invent entries, and do not repeat it unprompted.",
    lines,
  ].join("\n");
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [models, setModels] = useState<OllamaModel[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [activeModel, setActiveModel] = useState<OllamaModel | null>(null);

  const [status, setStatus] = useState<OllamaStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [simulateOffline, setSimulateOffline] = useState(false);

  const [runtimeInfo, setRuntimeInfo] = useState<RuntimeInfo | null>(null);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);
  const [runtimeLoading, setRuntimeLoading] = useState(true);
  const [pendingApprovals, setPendingApprovals] = useState<ApprovalRecord[]>([]);

  const [chats, setChats] = useState<Chat[]>([]);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [defaultPreset, setDefaultPresetState] = useState<PresetId>(() =>
    readStoredPreset(),
  );
  const [activePreset, setActivePresetState] = useState<PresetId>(() =>
    readStoredPreset(),
  );
  const [streamResponses, setStreamResponsesState] = useState(() =>
    readStoredFlag(STREAM_KEY, true),
  );
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatingChatId, setGeneratingChatId] = useState<string | null>(null);

  const [memories, setMemories] = useState<MemoryItem[]>(() =>
    readStoredMemories(),
  );

  const [draftPrompt, setDraftPrompt] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchFocusTick, setSearchFocusTick] = useState(0);
  const [pullModalOpen, setPullModalOpen] = useState(false);

  const [pull, setPull] = useState<PullState | null>(null);
  const pullAbortRef = useRef<AbortController | null>(null);

  const [webSearchEnabled, setWebSearchEnabled] = useState(() =>
    readStoredFlag(WEB_SEARCH_KEY, false),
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

  useEffect(() => {
    storeValue(STREAM_KEY, String(streamResponses));
  }, [streamResponses]);

  useEffect(() => {
    storeValue(MEMORIES_KEY, JSON.stringify(memories));
  }, [memories]);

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
        const stored = readStoredValue(ACTIVE_MODEL_KEY);
        setActiveModel(
          (current) =>
            current ??
            loaded.find((model) => model.name === stored) ??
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

  const refreshRuntime = useCallback(async () => {
    setRuntimeLoading(true);
    try {
      const info = await getRuntimeInfo();
      setRuntimeInfo(info);
      setRuntimeError(null);
    } catch (error) {
      setRuntimeError(error instanceof Error ? error.message : String(error));
    } finally {
      setRuntimeLoading(false);
    }
  }, []);

  const refreshApprovals = useCallback(async () => {
    try {
      const pending = await listApprovals({ status: "pending" });
      setPendingApprovals(pending);
    } catch {
      /* backend offline — keep last known list */
    }
  }, []);

  useEffect(() => {
    void refreshRuntime();
    void refreshApprovals();
    const timer = window.setInterval(() => {
      void refreshApprovals();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [refreshRuntime, refreshApprovals]);

  const activeChat = useMemo(
    () => chats.find((chat) => chat.id === activeChatId) ?? null,
    [chats, activeChatId],
  );

  const setActiveModelName = useCallback(
    (name: string) => {
      const model = models.find((entry) => entry.name === name);
      if (model) {
        setActiveModel(model);
        storeValue(ACTIVE_MODEL_KEY, model.name);
      }
    },
    [models],
  );

  const addPulledModel = useCallback((model: OllamaModel) => {
    setModels((prev) =>
      prev.some((entry) => entry.name === model.name) ? prev : [...prev, model],
    );
    setActiveModel(model);
    storeValue(ACTIVE_MODEL_KEY, model.name);
  }, []);

  const setActivePreset = useCallback(
    (preset: PresetId) => {
      setActivePresetState(preset);
      // Apply the chosen preset to the open chat as well, so follow-up
      // messages in that chat use the same system prompt.
      if (activeChatId) {
        setChats((prev) =>
          prev.map((chat) =>
            chat.id === activeChatId ? { ...chat, presetId: preset } : chat,
          ),
        );
      }
    },
    [activeChatId],
  );

  const setDefaultPreset = useCallback((preset: PresetId) => {
    setDefaultPresetState(preset);
    storeValue(DEFAULT_PRESET_KEY, preset);
  }, []);

  const setStreamResponses = useCallback((value: boolean) => {
    setStreamResponsesState(value);
  }, []);

  const newChat = useCallback(() => {
    abortRef.current?.abort();
    setActiveChatId(null);
    setActivePresetState(defaultPreset);
  }, [defaultPreset]);

  const openChat = useCallback(
    (id: string) => {
      abortRef.current?.abort();
      setActiveChatId(id);
      const chat = chats.find((entry) => entry.id === id);
      if (chat) setActivePresetState(chat.presetId);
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

  const addMemory = useCallback((content: string) => {
    const text = content.trim();
    if (!text) return;
    setMemories((prev) => [
      { id: uid(), content: text, source: "Manual", createdAt: Date.now() },
      ...prev,
    ]);
  }, []);

  const deleteMemory = useCallback((id: string) => {
    setMemories((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const startPull = useCallback(
    async (name: string) => {
      const trimmed = name.trim();
      if (!trimmed) return;
      if (pullAbortRef.current) return; // a pull is already running
      const controller = new AbortController();
      pullAbortRef.current = controller;
      setPull({
        name: trimmed,
        phase: "pulling",
        progress: { status: "Starting", percent: 0, completedBytes: 0, totalBytes: 0 },
        error: "",
      });
      try {
        const model = await pullModel(
          trimmed,
          (progress) => {
            setPull((current) =>
              current && current.name === trimmed
                ? { ...current, progress }
                : current,
            );
          },
          controller.signal,
        );
        addPulledModel(model);
        setPull({
          name: trimmed,
          phase: "done",
          progress: { status: "Success", percent: 100, completedBytes: 0, totalBytes: 0 },
          error: "",
        });
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          setPull(null);
        } else {
          setPull({
            name: trimmed,
            phase: "error",
            progress: null,
            error:
              error instanceof Error ? error.message : "Could not pull that model.",
          });
        }
      } finally {
        if (pullAbortRef.current === controller) pullAbortRef.current = null;
      }
    },
    [addPulledModel],
  );

  const cancelPull = useCallback(() => {
    pullAbortRef.current?.abort();
    pullAbortRef.current = null;
    setPull(null);
  }, []);

  const dismissPull = useCallback(() => {
    // Only clears finished/failed pull state; an active pull keeps running in
    // the background and stays visible when the dialog is reopened.
    if (pullAbortRef.current) return;
    setPull(null);
  }, []);

  const sendMessage = useCallback(
    async (content: string) => {
      const text = content.trim();
      if (!text || isGenerating) return;
      // Never send with an implicit fallback model: the user must pick one.
      if (!activeModel) return;

      const modelName = activeModel.name;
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

      if (memories.length > 0) {
        apiMessages.push({
          role: "system",
          content: memorySystemPrompt(memories),
        });
      }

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
          // Search is best-effort; tell the model why no context was added.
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
                  updatedAt: Date.now(),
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
      let buffered = "";
      let bufferedFlushed = false;
      const flushBuffer = () => {
        if (bufferedFlushed) return;
        bufferedFlushed = true;
        if (buffered) {
          appendToken(buffered);
          buffered = "";
        }
      };

      try {
        if (!streamResponses) {
          markedThinking = true;
          patchMessage({ thinking: true });
        }
        for await (const event of streamChat(apiMessages, modelName, {
          signal: controller.signal,
          presetId: activePreset,
          temperature: 0.7,
        })) {
          if (event.type === "thinking") {
            if (streamResponses && !markedThinking) {
              markedThinking = true;
              patchMessage({ thinking: true });
            }
          } else if (streamResponses) {
            if (markedThinking) {
              markedThinking = false;
              patchMessage({ thinking: false });
            }
            appendToken(event.text);
          } else {
            // "Stream responses" is off: hold tokens and reveal the reply
            // once the model has finished.
            buffered += event.text;
          }
        }
        if (!streamResponses) {
          flushBuffer();
          if (markedThinking) {
            markedThinking = false;
            patchMessage({ thinking: false });
          }
        }
      } catch (error) {
        const aborted =
          controller.signal.aborted ||
          (error instanceof DOMException && error.name === "AbortError");
        if (!streamResponses) flushBuffer();
        if (!aborted) {
          const detail =
            error instanceof Error && error.message
              ? error.message
              : "The local model stopped responding.";
          setChats((prev) =>
            prev.map((chat) =>
              chat.id === chatId
                ? {
                    ...chat,
                    messages: chat.messages.map((message) =>
                      message.id === assistantMessage.id
                        ? {
                            ...message,
                            thinking: false,
                            error: true,
                            content: message.content || detail,
                          }
                        : message,
                    ),
                  }
                : chat,
            ),
          );
        } else {
          patchMessage({ thinking: false });
        }
      } finally {
        setIsGenerating(false);
        setGeneratingChatId(null);
        if (abortRef.current === controller) abortRef.current = null;
      }
    },
    [
      activeChat,
      activeModel,
      activePreset,
      isGenerating,
      webSearchEnabled,
      firecrawlKey,
      memories,
      streamResponses,
    ],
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
    runtimeInfo,
    runtimeError,
    runtimeLoading,
    refreshRuntime,
    pendingApprovals,
    refreshApprovals,
    chats,
    activeChat,
    activeChatId,
    activePreset,
    setActivePreset,
    defaultPreset,
    setDefaultPreset,
    streamResponses,
    setStreamResponses,
    isGenerating,
    generatingChatId,
    newChat,
    openChat,
    deleteChat,
    clearChats,
    sendMessage,
    stopGeneration,
    memories,
    addMemory,
    deleteMemory,
    draftPrompt,
    setDraftPrompt,
    webSearchEnabled,
    setWebSearchEnabled,
    firecrawlKey,
    setFirecrawlKey,
    pull,
    startPull,
    cancelPull,
    dismissPull,
    searchQuery,
    setSearchQuery,
    searchFocusTick,
    requestSearchFocus: () => setSearchFocusTick((tick) => tick + 1),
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

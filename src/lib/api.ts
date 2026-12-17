/**
 * Cyphenquial API layer.
 *
 * This file is the only place that knows how to talk to the backend.
 * The UI talks to the FastAPI server (BACKEND_BASE_URL), which in turn
 * talks to Ollama (OLLAMA_BASE_URL). Exported names and signatures are the
 * same as the old mock version, so no component needs to change.
 *
 * Backend endpoints used:
 *   GET  /health  -> { backend, ollama, version? }
 *   GET  /models  -> Ollama's installed models (name, size, modified_at, details)
 *   POST /chat    -> SSE stream: data: {token} ... data: {done} | {error}
 *   POST /pull    -> SSE stream: data: {status, percent, completed, total}
 *                    ... data: {done, model} | {error}
 */
import type { PresetId } from "./presets";

const DEFAULT_BACKEND_BASE_URL = "http://127.0.0.1:8000";

export const BACKEND_BASE_URL = (
  (import.meta.env.VITE_BACKEND_URL as string | undefined) ??
  DEFAULT_BACKEND_BASE_URL
).replace(/\/$/, "");

export const OLLAMA_BASE_URL = "http://127.0.0.1:11434";

export type Role = "system" | "user" | "assistant";

export interface ApiMessage {
  role: Role;
  content: string;
}

export interface ChatMessage extends ApiMessage {
  id: string;
  createdAt: number;
  model?: string;
  preset?: PresetId;
  /** Marks a message that failed mid-stream. */
  error?: boolean;
  /** True while the model is reasoning before the answer streams. */
  thinking?: boolean;
}

export interface OllamaModel {
  name: string;
  sizeBytes: number;
  family: string;
  parameterSize: string;
  quantization: string;
  modifiedAt: string;
}

export interface OllamaStatus {
  running: boolean;
  version?: string;
  baseUrl: string;
  latencyMs?: number;
  checkedAt: number;
}

export interface StreamChatOptions {
  signal?: AbortSignal;
  presetId?: PresetId;
  temperature?: number;
}

export interface PullProgress {
  status: string;
  percent: number;
  completedBytes: number;
  totalBytes: number;
}

export interface WebResult {
  title: string;
  url: string;
  snippet: string;
}

const BACKEND_DOWN = "Can't reach the Cyphenquial backend. Is it running on port 8000?";

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

async function fetchWithTimeout(
  url: string,
  ms: number,
  init: RequestInit = {},
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), ms);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}

/** Pulls a readable message out of an error response (FastAPI or Ollama). */
async function readError(res: Response): Promise<string> {
  const text = await res.text().catch(() => "");
  try {
    const json = JSON.parse(text);
    const msg = json.error ?? json.detail;
    if (typeof msg === "string") return msg;
    if (msg) return JSON.stringify(msg);
  } catch {
    /* not JSON, fall through */
  }
  return text || `Backend error ${res.status}`;
}

function capitalize(value: string): string {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : value;
}

/** Parse an SSE response body into JSON events. */
async function* readSse(
  res: Response,
): AsyncGenerator<Record<string, unknown>> {
  if (!res.body) throw new Error("The backend returned an empty stream.");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const events = buffer.split("\n\n");
      buffer = events.pop() ?? ""; // keep the incomplete tail for the next read

      for (const event of events) {
        const line = event
          .split("\n")
          .find((entry) => entry.startsWith("data:"));
        if (!line) continue;
        const raw = line.slice(5).trim();
        if (!raw) continue;
        try {
          yield JSON.parse(raw) as Record<string, unknown>;
        } catch {
          // Ignore malformed keep-alive or partial payloads.
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

interface RawModel {
  name: string;
  size: number;
  modified_at?: string;
  details?: {
    family?: string;
    parameter_size?: string;
    quantization_level?: string;
  };
}

function mapModel(raw: RawModel): OllamaModel {
  return {
    name: raw.name,
    sizeBytes: raw.size,
    family: capitalize(raw.details?.family ?? raw.name.split(":")[0]),
    parameterSize: raw.details?.parameter_size ?? "—",
    quantization: raw.details?.quantization_level ?? "—",
    modifiedAt: raw.modified_at ?? new Date().toISOString(),
  };
}

/* ------------------------------------------------------------------ */
/* Status + models (real)                                              */
/* ------------------------------------------------------------------ */

export async function getOllamaStatus(): Promise<OllamaStatus> {
  const started = performance.now();
  try {
    const res = await fetchWithTimeout(`${BACKEND_BASE_URL}/health`, 3000);
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    return {
      running: data.ollama === true,
      version: typeof data.version === "string" ? data.version : undefined,
      baseUrl: OLLAMA_BASE_URL,
      latencyMs: Math.round(performance.now() - started),
      checkedAt: Date.now(),
    };
  } catch {
    // Backend unreachable counts as "not running" for the UI.
    return { running: false, baseUrl: OLLAMA_BASE_URL, checkedAt: Date.now() };
  }
}

export async function listModels(): Promise<OllamaModel[]> {
  try {
    const res = await fetchWithTimeout(`${BACKEND_BASE_URL}/models`, 5000);
    if (!res.ok) throw new Error(await readError(res));
    const raw: RawModel[] = await res.json();
    return raw.map(mapModel);
  } catch (err) {
    console.error("listModels failed:", err);
    return [];
  }
}

/* ------------------------------------------------------------------ */
/* Web search (Firecrawl)                                              */
/* ------------------------------------------------------------------ */

/**
 * Search the web through the backend's Firecrawl bridge. The optional key
 * overrides what the backend has configured via FIRECRAWL_API_KEY.
 */
export async function searchWeb(
  query: string,
  apiKey?: string,
  signal?: AbortSignal,
): Promise<WebResult[]> {
  let res: Response;
  try {
    res = await fetch(`${BACKEND_BASE_URL}/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, ...(apiKey ? { api_key: apiKey } : {}) }),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) throw new DOMException("Search cancelled", "AbortError");
    throw new Error(BACKEND_DOWN);
  }
  if (!res.ok) throw new Error(await readError(res));
  const data = (await res.json()) as { results?: WebResult[] };
  return data.results ?? [];
}

/** Formats search results as a system message the model can reason over. */
export function webContextMessage(query: string, results: WebResult[]): string {
  const listings = results
    .map(
      (result, index) =>
        `[${index + 1}] ${result.title}${result.url ? ` — ${result.url}` : ""}\n${result.snippet}`,
    )
    .join("\n\n");
  return [
    `The user's question was answered with live web search results (via Firecrawl) for: "${query}".`,
    "Use the results below where they are relevant. Cite sources inline as [1], [2] matching the numbers, and say so when the results do not cover the question.",
    "",
    listings,
  ].join("\n");
}

/* ------------------------------------------------------------------ */
/* Pull model (real)                                                   */
/* ------------------------------------------------------------------ */

export async function pullModel(
  name: string,
  onProgress: (progress: PullProgress) => void,
  signal?: AbortSignal,
): Promise<OllamaModel> {
  const trimmed = name.trim();
  if (!trimmed) {
    throw new Error("Enter a model name to pull.");
  }

  let res: Response;
  try {
    res = await fetch(`${BACKEND_BASE_URL}/pull`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: trimmed }),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) {
      throw new DOMException("Pull cancelled", "AbortError");
    }
    throw new Error(BACKEND_DOWN);
  }

  if (!res.ok || !res.body) throw new Error(await readError(res));

  let completedBytes = 0;
  let totalBytes = 0;

  try {
    for await (const event of readSse(res)) {
      if (event.error) throw new Error(String(event.error));

      if (event.done) {
        onProgress({
          status: "Success",
          percent: 100,
          completedBytes: totalBytes || completedBytes,
          totalBytes: totalBytes || completedBytes,
        });

        const raw = event.model as RawModel | null | undefined;
        if (raw) return mapModel(raw);

        // The pull finished but Ollama did not list the model yet; fall back to
        // a constructed entry so the UI can select it immediately.
        const listed = await listModels();
        const match = listed.find(
          (model) =>
            model.name === trimmed ||
            model.name === `${trimmed}:latest` ||
            model.name.startsWith(`${trimmed}:`),
        );
        if (match) return match;

        return {
          name: trimmed.includes(":") ? trimmed : `${trimmed}:latest`,
          sizeBytes: totalBytes || completedBytes,
          family: capitalize(trimmed.split(/[:/]/)[0]),
          parameterSize:
            trimmed.match(/(\d+(?:\.\d+)?b)/i)?.[1]?.toUpperCase() ?? "—",
          quantization: "—",
          modifiedAt: new Date().toISOString(),
        };
      }

      completedBytes = Number(event.completed ?? completedBytes) || 0;
      totalBytes = Number(event.total ?? totalBytes) || 0;
      onProgress({
        status: String(event.status ?? "Pulling"),
        percent: Math.max(0, Math.min(Number(event.percent ?? 0), 100)),
        completedBytes,
        totalBytes,
      });
    }
  } catch (err) {
    if (
      signal?.aborted ||
      (err instanceof DOMException && err.name === "AbortError")
    ) {
      throw new DOMException("Pull cancelled", "AbortError");
    }
    throw err;
  }

  throw new Error("The pull ended before the model was ready.");
}

/* ------------------------------------------------------------------ */
/* Streaming chat (real)                                               */
/* ------------------------------------------------------------------ */

/**
 * Async event generator. Sends the conversation to POST /chat and yields each
 * event as it arrives over SSE:
 *   { type: "thinking"; text } — model reasoning, shown as a status indicator
 *   { type: "token"; text }    — the visible answer
 * Stops quietly if `signal` aborts; throws an Error (shown in the chat view)
 * if the backend or Ollama fails.
 */
export type ChatStreamEvent =
  | { type: "thinking"; text: string }
  | { type: "token"; text: string };

export async function* streamChat(
  messages: ApiMessage[],
  model: string,
  options: StreamChatOptions = {},
): AsyncGenerator<ChatStreamEvent> {
  const { signal, temperature } = options;
  // presetId is accepted but not sent yet (system-prompt presets come later).

  // Only send what the backend needs (drops id, createdAt, error, etc.).
  const payload: Record<string, unknown> = {
    model,
    messages: messages.map(({ role, content }) => ({ role, content })),
  };
  if (temperature !== undefined) payload.temperature = temperature;

  try {
    let res: Response;
    try {
      res = await fetch(`${BACKEND_BASE_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal,
      });
    } catch (err) {
      if (signal?.aborted) return;
      throw new Error(BACKEND_DOWN);
    }

    if (!res.ok || !res.body) throw new Error(await readError(res));

    for await (const data of readSse(res)) {
      if (data.error) throw new Error(String(data.error));
      if (data.thinking)
        yield { type: "thinking", text: data.thinking as string };
      if (data.token) yield { type: "token", text: data.token as string };
      if (data.done) return;
    }
  } catch (err) {
    // A user-initiated stop is not an error.
    if (signal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
      return;
    }
    throw err;
  }
}
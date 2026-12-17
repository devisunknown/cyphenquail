"""Cyphenquial backend.

Small FastAPI bridge between the React UI and a local Ollama server. It keeps
the browser free of Ollama's CORS rules and turns Ollama's newline-delimited
JSON streams into server-sent events the frontend can consume.

Run it with:
    uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

Endpoints:
    GET  /health -> { backend, ollama, version? }
    GET  /models -> Ollama's installed models, passed through unchanged
    POST /chat   -> SSE: data: {thinking} ... data: {token} ... data: {done}
                    | {error}
    POST /pull   -> SSE: data: {status, percent, completed, total} ...
                          data: {done, model} | {error}
    POST /search -> { results: [{title, url, snippet}] } (Firecrawl)
"""

import json
import os
from typing import Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

app = FastAPI(title="Cyphenquial backend", version="0.1.0")

# The Vite dev server runs on 127.0.0.1:1420, and the packaged Tauri app loads
# from a tauri:// origin. The regex also covers other local dev ports.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:1420",
        "http://localhost:1420",
        "tauri://localhost",
        "http://tauri.localhost",
    ],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)

# Agent tool runtime: /api/tools, /api/agents, /api/runs, /api/approvals, ...
from backend.runtime.api import router as runtime_router  # noqa: E402

app.include_router(runtime_router)


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    model: str
    messages: List[Message]
    temperature: Optional[float] = None


class PullRequest(BaseModel):
    name: str


class SearchRequest(BaseModel):
    query: str
    api_key: Optional[str] = None  # overrides FIRECRAWL_API_KEY when provided
    limit: int = 5


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


_THINKING_CAPABLE: Dict[str, bool] = {}


async def _model_supports_thinking(model: str) -> bool:
    """Report whether Ollama lists the "thinking" capability for a model.

    Hybrid reasoning models (e.g. qwen3) force a reasoning block into the
    generation prompt. Sending ``think: false`` for them does not remove that
    reasoning; it leaks into the content channel. Keeping ``think: true`` for
    capable models routes reasoning to Ollama's separate ``thinking`` field,
    which the SSE stream already forwards as thinking events.
    """
    if model in _THINKING_CAPABLE:
        return _THINKING_CAPABLE[model]
    supported = False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(f"{OLLAMA}/api/show", json={"model": model})
            capabilities = response.json().get("capabilities") or []
            supported = any(str(item).lower() == "thinking" for item in capabilities)
    except (httpx.HTTPError, ValueError):
        supported = False
    _THINKING_CAPABLE[model] = supported
    return supported


# Some models (e.g. deepseek-r1 distills) ignore the "think" flag and inline
# their reasoning in the content stream. These tags wrap that reasoning.
THINK_OPEN = "<" + "think" + ">"
THINK_CLOSE = "</" + "think" + ">"


def _error_message(response: httpx.Response, body: bytes) -> str:
    text = body.decode(errors="replace").strip()
    if text:
        return text
    return f"Ollama returned HTTP {response.status_code}"


class _ThinkFilter:
    """Split inline think-tag reasoning out of content tokens.

    Token boundaries can land in the middle of a tag, so unmatched text is
    buffered until it is safe to emit. feed() returns the reasoning and the
    answer portions of each token; flush() releases whatever is left.
    """

    def __init__(self) -> None:
        self.buffer = ""
        self.in_think = False

    # Longest partial tag we may need to hold back between tokens.
    TAG_HOLD = max(len(THINK_OPEN), len(THINK_CLOSE)) - 1

    def feed(self, token: str) -> "tuple[str, str]":
        self.buffer += token
        thinking: List[str] = []
        content: List[str] = []

        while True:
            if self.in_think:
                index = self.buffer.find(THINK_CLOSE)
                if index == -1:
                    hold = min(len(self.buffer), self.TAG_HOLD)
                    if len(self.buffer) > hold:
                        thinking.append(self.buffer[:-hold])
                        self.buffer = self.buffer[-hold:]
                    break
                thinking.append(self.buffer[:index])
                self.buffer = self.buffer[index + len(THINK_CLOSE):]
                self.in_think = False
            else:
                open_index = self.buffer.find(THINK_OPEN)
                close_index = self.buffer.find(THINK_CLOSE)
                if open_index != -1 and (
                    close_index == -1 or open_index < close_index
                ):
                    content.append(self.buffer[:open_index])
                    self.buffer = self.buffer[open_index + len(THINK_OPEN):]
                    self.in_think = True
                    continue
                if close_index != -1:
                    # Stray close tag with no opener: keep the text, drop it.
                    content.append(self.buffer[:close_index])
                    self.buffer = self.buffer[close_index + len(THINK_CLOSE):]
                    continue
                hold = min(len(self.buffer), self.TAG_HOLD)
                if len(self.buffer) > hold:
                    content.append(self.buffer[:-hold])
                    self.buffer = self.buffer[-hold:]
                break

        return "".join(thinking), "".join(content)

    def flush(self) -> "tuple[str, str]":
        thinking, content = "", ""
        if self.in_think:
            thinking = self.buffer
        else:
            # Drop any stray close tag that never had a matching opener.
            content = self.buffer.replace(THINK_CLOSE, "")
        self.buffer = ""
        return thinking, content


@app.get("/health")
async def health():
    """Report backend + Ollama availability without failing the request."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(f"{OLLAMA}/api/version")
        response.raise_for_status()
        version = response.json().get("version")
        return {"backend": "ok", "ollama": True, "version": version}
    except (httpx.HTTPError, ValueError):
        return {"backend": "ok", "ollama": False}


@app.get("/models")
async def models():
    """Proxy Ollama's installed model list unchanged."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA}/api/tags")
        response.raise_for_status()
        return response.json().get("models", [])
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Cannot reach Ollama at {OLLAMA}: {exc}"
        ) from exc


@app.post("/chat")
async def chat(req: ChatRequest):
    """Stream one assistant reply from Ollama as SSE thinking/token events."""

    async def stream():
        options = {"num_ctx": 4096}
        if req.temperature is not None:
            options["temperature"] = req.temperature

        payload = {
            "model": req.model,
            "messages": [m.model_dump() for m in req.messages],
            "stream": True,
            # Route hybrid-model reasoning to Ollama's thinking channel instead
            # of letting it leak into visible content. Non-thinking models get
            # the flag off so Ollama does not reject the request.
            "think": await _model_supports_thinking(req.model),
            "keep_alive": "5m",  # unload the model after 5 idle minutes
            "options": options,
        }

        try:
            async with httpx.AsyncClient(timeout=None) as client:
                request = client.build_request(
                    "POST", f"{OLLAMA}/api/chat", json=payload
                )
                response = await client.send(request, stream=True)

                if response.status_code != 200:
                    body = await response.aread()
                    yield _sse({"error": _error_message(response, body)})
                    await response.aclose()
                    return

                # Safety net: some models inline their reasoning in the
                # content even with the flag off. Route it to the thinking
                # channel so the chat never shows it.
                think_filter = _ThinkFilter()
                try:
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if chunk.get("error"):
                            yield _sse({"error": str(chunk["error"])})
                            return

                        message = chunk.get("message", {})
                        thinking_text = message.get("thinking") or ""
                        content_text = message.get("content") or ""

                        inline_thinking, content_text = think_filter.feed(
                            content_text
                        )
                        thinking_text += inline_thinking

                        if thinking_text:
                            yield _sse({"thinking": thinking_text})
                        if content_text:
                            yield _sse({"token": content_text})

                        if chunk.get("done"):
                            tail_thinking, tail_content = think_filter.flush()
                            if tail_thinking:
                                yield _sse({"thinking": tail_thinking})
                            if tail_content:
                                yield _sse({"token": tail_content})
                            yield _sse({"done": True})
                            return
                finally:
                    await response.aclose()

                yield _sse({"done": True})
        except httpx.HTTPError as exc:
            yield _sse({"error": f"Cannot reach Ollama at {OLLAMA}: {exc}"})

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers=SSE_HEADERS
    )


async def _find_model(name: str) -> Optional[dict]:
    """Return Ollama's entry for a freshly pulled model, if it is listed."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA}/api/tags")
        response.raise_for_status()
        wanted = name if ":" in name else f"{name}:latest"
        models = response.json().get("models", [])
        # Exact tag match only: "qwen3" means "qwen3:latest" to Ollama and must
        # never resolve to a different tag such as "qwen3:4b".
        for model in models:
            if model.get("name", "") in (name, wanted):
                return model
        return None
    except (httpx.HTTPError, ValueError):
        pass
    return None


@app.post("/pull")
async def pull(req: PullRequest):
    """Pull a model from the Ollama library and stream aggregate progress."""
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Enter a model name to pull.")

    async def stream():
        # Ollama reports progress per layer/digest. Sum those layers so the UI
        # gets one honest 0-100 percentage instead of a jumping per-layer value.
        layers: Dict[str, Dict[str, int]] = {}
        pulled = False

        def aggregate(chunk: dict, status: str) -> dict:
            digest = chunk.get("digest")
            total = chunk.get("total")
            completed = chunk.get("completed")

            if digest and total is not None:
                previous = layers.get(digest)
                if previous is None:
                    layers[digest] = {
                        "total": int(total),
                        "completed": int(completed or 0),
                    }
                else:
                    previous["total"] = int(total)
                    previous["completed"] = max(
                        previous["completed"], int(completed or 0)
                    )

            total_all = sum(layer["total"] for layer in layers.values())
            completed_all = sum(
                layer["completed"] for layer in layers.values()
            )
            percent = (
                round(completed_all / total_all * 100) if total_all else 0
            )
            return {
                "status": status,
                "percent": max(0, min(percent, 99)),
                "completed": completed_all,
                "total": total_all,
            }

        try:
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream(
                    "POST",
                    f"{OLLAMA}/api/pull",
                    json={"name": name, "stream": True},
                ) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        yield _sse({"error": _error_message(response, body)})
                        return

                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if chunk.get("error"):
                            yield _sse({"error": str(chunk["error"])})
                            return

                        status = chunk.get("status") or "Pulling"
                        if status == "success":
                            pulled = True
                            break

                        yield _sse(aggregate(chunk, status))
        except httpx.HTTPError as exc:
            yield _sse({"error": f"Cannot reach Ollama at {OLLAMA}: {exc}"})
            return

        if not pulled:
            yield _sse({"error": "Ollama ended the pull before it finished."})
            return

        model = await _find_model(name)
        yield _sse({"done": True, "model": model})

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers=SSE_HEADERS
    )


FIRECRAWL_URL = "https://api.firecrawl.dev/v1/search"


@app.post("/search")
async def search(req: SearchRequest):
    """Web search through Firecrawl; results feed the chat context window."""
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Enter a search query.")

    key = (req.api_key or os.getenv("FIRECRAWL_API_KEY") or "").strip()
    if not key:
        raise HTTPException(
            status_code=400,
            detail="No Firecrawl API key. Add one in Settings, or set "
            "FIRECRAWL_API_KEY when starting the backend.",
        )

    payload = {"query": query, "limit": max(1, min(req.limit, 10))}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                FIRECRAWL_URL,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Firecrawl unreachable: {exc}") from exc

    if response.status_code == 401 or response.status_code == 403:
        raise HTTPException(
            status_code=400, detail="Firecrawl rejected the API key."
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Firecrawl returned HTTP {response.status_code}.",
        )

    data = response.json()
    web = data.get("data", [])
    if isinstance(web, dict):  # v1 nests results under data.web
        web = web.get("web") or web.get("results") or []

    results = []
    for item in web:
        url = item.get("url") or ""
        results.append(
            {
                "title": item.get("title") or url,
                "url": url,
                "snippet": (item.get("description") or item.get("markdown") or "")[:600],
            }
        )
    return {"results": results}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)

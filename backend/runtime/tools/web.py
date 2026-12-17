"""External web search tool.

Separately permissioned (network.access) and high risk, so every call requires
explicit user approval. The API key only ever comes from the host environment,
never from agent arguments, and is never returned in the result.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

import httpx
from pydantic import Field

from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext

registry = get_registry()

FIRECRAWL_URL = "https://api.firecrawl.dev/v1/search"


class WebSearchArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


@registry.tool(
    name="web_search",
    description="Search the live web via Firecrawl for current information. External network access; requires explicit approval.",
    category=ToolCategory.WEB,
    permissions=[Permission.NETWORK_ACCESS],
    risk=RiskLevel.HIGH,
    input_schema=WebSearchArgs,
    timeout_seconds=45.0,
    tags=["network", "external"],
)
async def web_search(ctx: ToolContext, args: WebSearchArgs) -> Dict[str, Any]:
    key = (os.getenv("FIRECRAWL_API_KEY") or "").strip()
    if not key:
        return {
            "success": False,
            "error": "No FIRECRAWL_API_KEY is configured on the backend. Ask the user to set it before using web_search.",
            "query": args.query,
            "results": [],
        }
    if ctx.run_id:
        pass
    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            response = await client.post(
                FIRECRAWL_URL,
                headers={"Authorization": f"Bearer {key}"},
                json={"query": args.query, "limit": args.limit},
            )
    except httpx.HTTPError as exc:
        return {"success": False, "error": f"Web search request failed: {exc.__class__.__name__}", "query": args.query, "results": []}
    if response.status_code in (401, 403):
        return {"success": False, "error": "Firecrawl rejected the configured API key.", "query": args.query, "results": []}
    if response.status_code != 200:
        return {"success": False, "error": f"Firecrawl returned HTTP {response.status_code}.", "query": args.query, "results": []}
    try:
        data = response.json()
    except ValueError:
        return {"success": False, "error": "Firecrawl returned a non-JSON response.", "query": args.query, "results": []}
    items = data.get("data", [])
    if isinstance(items, dict):
        items = items.get("web") or items.get("results") or []
    results: List[Dict[str, str]] = []
    for item in items[: args.limit]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        results.append({
            "title": str(item.get("title") or url)[:300],
            "url": url[:1000],
            "snippet": str(item.get("description") or item.get("markdown") or "")[:600],
        })
    return {"success": True, "query": args.query, "results": results, "count": len(results)}

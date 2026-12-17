"""Model client, prompt builders, planner and shared helpers for agents."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama

from .policy import AGENT_PROFILES, PolicyEngine, sanitize_object
from .registry import ToolRegistry, get_registry
from .schemas import RiskLevel, ToolContext, ToolDefinition, ToolResult

CORE_TOOLS: Dict[str, List[str]] = {
    "coding": ["read_file", "read_file_range", "list_directory", "search_workspace", "search_code", "edit_file", "create_file", "run_command", "run_tests", "inspect_project"],
    "document": ["read_file", "list_directory", "create_text_document", "create_docx", "create_pdf", "create_xlsx", "create_pptx", "inspect_docx", "inspect_pdf", "inspect_xlsx", "inspect_pptx"],
    "research": ["search_workspace", "search_code", "search_documentation", "search_dependencies", "read_file", "list_directory", "inspect_project", "git_log"],
    "testing": ["run_tests", "lint_code", "type_check", "read_file", "search_code", "analyze_code", "list_directory", "inspect_project"],
    "reviewer": ["read_file", "read_file_range", "list_directory", "search_workspace", "search_code", "git_diff", "git_status", "analyze_code", "detect_code_issues", "inspect_project"],
    "planner": ["inspect_project", "read_file", "list_directory", "search_workspace", "git_status"],
}

WEB_INTENT_RE = re.compile(r"\b(web|online|internet|latest|news|current|today|google|look\s+up|search\s+the\s+web)\b", re.IGNORECASE)


def strip_reasoning(text: Optional[str]) -> str:
    value = text or ""
    value = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", value, flags=re.S | re.I)
    if "<think" in value.lower():
        value = re.sub(r"<think(?:ing)?>.*", "", value, flags=re.S | re.I)
    value = value.strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json|markdown|md)?\s*", "", value, flags=re.I)
        value = re.sub(r"\s*```$", "", value)
    return value.strip()


def extract_json(text: Optional[str]) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, TypeError):
        pass
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(text, index)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            continue
    return None


def _native(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_native(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class OllamaModelClient:
    """LangChain chat model wrapper with a single JSON/text completion method."""

    def __init__(self, model: str, base_url: Optional[str] = None, temperature: float = 0.1, num_ctx: int = 8192):
        self.model = model
        self.base_url = (base_url or os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.temperature = temperature
        self.num_ctx = num_ctx

    async def complete(self, system: str, user: str, *, json_mode: bool = True, max_tokens: int = 1000) -> str:
        llm = ChatOllama(
            model=self.model,
            base_url=self.base_url,
            temperature=self.temperature,
            reasoning=False,
            num_ctx=self.num_ctx,
            num_predict=max_tokens,
            format="json" if json_mode else None,
            validate_model_on_init=False,
        )
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=user)])
        content = response.content
        if isinstance(content, list):
            parts: List[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    parts.append(str(item.get("text") or item.get("content") or ""))
            content = "".join(parts)
        return str(content or "")


@dataclass
class Decision:
    thought: str = ""
    done: bool = False
    summary: str = ""
    calls: List[Dict[str, Any]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.calls is None:
            self.calls = []


def parse_decision(raw: Optional[str]) -> Optional[Decision]:
    clean = strip_reasoning(raw)
    data = extract_json(clean)
    if data is None:
        return None
    raw_calls = data.get("calls")
    if not isinstance(raw_calls, list):
        raw_calls = data.get("tool_calls") if isinstance(data.get("tool_calls"), list) else []
    calls: List[Dict[str, Any]] = []
    for item in raw_calls[:4]:
        if not isinstance(item, dict):
            continue
        name = item.get("tool_name") or item.get("name") or item.get("tool")
        if not isinstance(name, str) or not name.strip():
            continue
        arguments = item.get("arguments", item.get("args", item.get("input", {})))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        calls.append({"tool_name": name.strip(), "arguments": arguments})
    summary = str(data.get("summary") or data.get("final_answer") or data.get("answer") or "").strip()
    thought = str(data.get("thought") or data.get("reasoning") or "").strip()
    done = bool(data.get("done")) or (not calls and bool(summary))
    return Decision(thought=thought, done=done, summary=summary, calls=calls)


def tool_signature(definition: ToolDefinition) -> str:
    schema = definition.input_schema.model_json_schema()
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    parts: List[str] = []
    for name, prop in props.items():
        if not isinstance(prop, dict):
            prop = {}
        kind = prop.get("type")
        if not kind:
            if isinstance(prop.get("anyOf"), list):
                kinds = [str(item.get("type", "any")) for item in prop["anyOf"] if isinstance(item, dict)]
                kind = "|".join(kinds) or "any"
            elif "items" in prop:
                kind = "array"
            elif "properties" in prop:
                kind = "object"
            else:
                kind = "any"
        if prop.get("enum"):
            kind = "enum"
        parts.append(f"{name}{'' if name in required else '?'}: {kind}")
    return f"{definition.name}({', '.join(parts)})"


def select_tools(policy: PolicyEngine, agent_id: str, task: Dict[str, Any], limit: int = 14) -> List[ToolDefinition]:
    visible = policy.visible_tools(agent_id)
    by_name = {definition.name: definition for definition in visible}
    chosen: Dict[str, ToolDefinition] = {}
    for name in task.get("required_tools") or []:
        if name in by_name:
            chosen[name] = by_name[name]
    for name in CORE_TOOLS.get(agent_id, []):
        if len(chosen) >= limit:
            break
        if name in by_name and name not in chosen:
            chosen[name] = by_name[name]
    text = f"{task.get('title', '')} {task.get('description', '')} {task.get('expected_output', '')}".lower()
    if agent_id == "research" and "web_search" in by_name and (WEB_INTENT_RE.search(text) or "web_search" in chosen):
        chosen.setdefault("web_search", by_name["web_search"])
    words = {word for word in re.findall(r"[a-z]{4,}", text) if word not in {"this", "that", "with", "from", "into", "have", "should", "please"}}
    # Network tools are only offered when the task actually asks for web
    # access (explicitly required or detected intent); never auto-included.
    remaining = [
        definition for definition in visible
        if definition.name not in chosen and definition.name != "web_search"
    ]

    def score(definition: ToolDefinition) -> Tuple[int, int, int]:
        haystack = f"{definition.name} {definition.description} {' '.join(definition.tags)}".lower()
        overlap = sum(1 for word in words if word in haystack or word.rstrip("s") in haystack)
        safe = 1 if definition.risk in {RiskLevel.LOW, RiskLevel.MEDIUM} else 0
        return (overlap, safe, -len(definition.name))

    for definition in sorted(remaining, key=score, reverse=True):
        if len(chosen) >= limit:
            break
        chosen[definition.name] = definition
    ordered = [chosen[name] for name in (task.get("required_tools") or []) if name in chosen]
    for definition in chosen.values():
        if definition not in ordered:
            ordered.append(definition)
    return ordered[:limit]


def fallback_plan(request: str, forced_agent: Optional[str], max_tasks: int = 8) -> Dict[str, Any]:
    lower = request.lower()
    web_intent = bool(WEB_INTENT_RE.search(lower))
    strong_code = any(k in lower for k in ["script", "code", "function", "bug", "component", "api", "endpoint", "refactor", "compile", "debug", "class", "module", "implement", "typescript", "python", "javascript", "react", "backend", "frontend"])
    code_intent = strong_code or any(k in lower for k in ["fix", "build", "add ", "create a", "page", "test"])
    doc_intent = any(k in lower for k in ["document", "report", "pdf", "docx", "word ", "spreadsheet", "excel", "xlsx", "presentation", "slides", "powerpoint", "pptx", "memo", "letter", "proposal", "invoice", "resume", "blog post"])
    research_intent = any(k in lower for k in ["research", "find out", "investigate", "explain", "summarize", "summarise", "compare", "what is", "who is", "overview", "search", "latest", "news"])
    test_intent = any(k in lower for k in ["test", "pytest", "verify", "validate"])
    review_intent = any(k in lower for k in ["review", "audit", "check for bugs"])

    def mk(tid: str, title: str, description: str, agent: str, deps: Optional[List[str]] = None, tools: Optional[List[str]] = None, expected: str = "") -> Dict[str, Any]:
        return {
            "id": tid,
            "title": title,
            "description": description,
            "agent": agent,
            "dependencies": deps or [],
            "required_tools": tools or [],
            "expected_output": expected,
            "risk": "medium" if agent in {"coding", "document"} else "low",
            "writes_files": agent in {"coding", "document"},
        }

    if forced_agent:
        tools = ["web_search"] if forced_agent == "research" and web_intent else []
        tasks = [mk("t1", "Complete the request", request, forced_agent, tools=tools, expected="A clear final result")]
        return {"summary": f"Single {forced_agent} task (requested agent).", "tasks": tasks[:max_tasks]}

    if strong_code or (code_intent and not doc_intent):
        tasks = [mk("t1", "Implement the requested change", request, "coding", expected="Code changes applied or inspection findings")]
        if test_intent:
            tasks.append(mk("t2", "Run tests and verify", "Run the test suite and report results", "testing", deps=["t1"], expected="Test results"))
        if review_intent:
            deps = ["t1"] + (["t2"] if test_intent else [])
            tasks.append(mk(f"t{len(tasks) + 1}", "Review the change", "Review the changes for bugs and risks", "reviewer", deps=deps, expected="Review findings"))
        return {"summary": "Heuristic plan for a coding request.", "tasks": tasks[:max_tasks]}

    if doc_intent:
        tasks: List[Dict[str, Any]] = []
        if research_intent or web_intent:
            tasks.append(mk("t1", "Research the topic", request, "research", tools=["web_search"] if web_intent else [], expected="Relevant facts and sources"))
        dep = ["t1"] if tasks else []
        tasks.append(mk(f"t{len(tasks) + 1}", "Create the document", request, "document", deps=dep, expected="A finished document saved in the workspace"))
        return {"summary": "Heuristic plan for a document request.", "tasks": tasks[:max_tasks]}

    tools = ["web_search"] if web_intent else []
    return {
        "summary": "Heuristic research plan.",
        "tasks": [mk("t1", "Research and answer", request, "research", tools=tools, expected="A concise factual answer")][:max_tasks],
    }


def normalise_plan(data: Optional[Dict[str, Any]], max_tasks: int, forced_agent: Optional[str]) -> Optional[Dict[str, Any]]:
    if not isinstance(data, dict):
        return None
    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        return None
    registry = get_registry()
    policy = get_policy()
    tasks: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_tasks[: max(1, min(max_tasks, 8))]:
        if not isinstance(raw, dict):
            continue
        agent = str(raw.get("agent") or "coding").strip().lower()
        if forced_agent:
            agent = forced_agent
        if agent not in AGENT_PROFILES:
            agent = "coding"
        # Planner/orchestrator are system roles, not specialist task workers.
        if not forced_agent and agent in {"planner", "orchestrator"}:
            agent = "research"
        base_id = str(raw.get("id") or f"t{len(tasks) + 1}").strip() or f"t{len(tasks) + 1}"
        tid = base_id if base_id not in seen else f"t{len(tasks) + 1}"
        while tid in seen:
            tid = f"t{len(seen) + 1}"
        visible = {definition.name for definition in policy.visible_tools(agent)}
        raw_required = raw.get("required_tools")
        required = [name for name in raw_required if isinstance(name, str) and name in visible] if isinstance(raw_required, list) else []
        previous = [task["id"] for task in tasks]
        raw_deps = raw.get("dependencies")
        dependencies: List[str] = []
        if isinstance(raw_deps, list):
            for dep in raw_deps:
                if isinstance(dep, str) and dep in previous and dep not in dependencies:
                    dependencies.append(dep)
        title = str(raw.get("title") or f"Task {len(tasks) + 1}").strip()[:160] or f"Task {len(tasks) + 1}"
        description = str(raw.get("description") or title).strip()[:2000]
        expected = str(raw.get("expected_output") or "").strip()[:600]
        risk = str(raw.get("risk") or "low").strip().lower()
        if risk not in {"low", "medium", "high", "critical"}:
            risk = "low"
        tasks.append({
            "id": tid,
            "title": title,
            "description": description,
            "agent": agent,
            "dependencies": dependencies,
            "required_tools": required,
            "expected_output": expected,
            "risk": risk,
            "writes_files": bool(raw.get("writes_files")) or agent in {"coding", "document"},
        })
        seen.add(tid)
    if not tasks:
        return None
    summary = str(data.get("summary") or "").strip()[:500] or f"{len(tasks)} task plan for the request."
    del registry
    return {"summary": summary, "tasks": tasks}


async def create_plan(client: Any, request: str, workspace: str, max_tasks: int, forced_agent: Optional[str] = None) -> Dict[str, Any]:
    max_tasks = max(1, min(int(max_tasks or 1), 8))
    catalog: List[str] = []
    specialist_ids = [pid for pid in AGENT_PROFILES if pid not in {"planner", "orchestrator"}]
    assignable = [forced_agent] if forced_agent else specialist_ids
    for pid in assignable:
        profile = AGENT_PROFILES[pid]
        names = ", ".join(definition.name for definition in get_policy().visible_tools(pid))
        catalog.append(f"- {pid} ({profile.name}): {profile.description} Tools: {names}")
    allowed_agents = list(assignable)
    system = (
        "You are the Planner Agent for a local AI harness. Break the user's request into the smallest useful task plan.\n"
        "Available specialist agents and tools:\n" + "\n".join(catalog) + "\n\n"
        "Return ONLY a JSON object with this shape:\n"
        '{"summary": "one sentence", "tasks": [{"id": "t1", "title": "...", "description": "...", "agent": "coding", '
        '"dependencies": [], "required_tools": ["tool_name"], "expected_output": "...", "risk": "low", "writes_files": false}]}\n'
        "Rules:\n"
        f"- Use 1 to {max_tasks} tasks. Simple requests need one task.\n"
        f"- Allowed agents: {', '.join(allowed_agents)}.\n"
        "- dependencies may only reference task ids that appear earlier in the list (t1 before t2).\n"
        "- required_tools must be tool names listed for that agent; use [] when unsure.\n"
        "- writes_files is true for coding/document tasks that create or modify files.\n"
        "- Prefer research for gathering information, coding for code changes, testing for running tests, reviewer for review, document for documents.\n"
        "- You cannot call tools yourself; plan only."
    )
    user = f"Workspace: {workspace}\n\nUser request:\n{request[:4000]}\n\nProduce the JSON plan now."
    try:
        raw = await client.complete(system, user, json_mode=True, max_tokens=1000)
        plan = normalise_plan(extract_json(strip_reasoning(raw)), max_tasks, forced_agent)
        if plan:
            return plan
    except Exception:
        pass
    plan = fallback_plan(request, forced_agent, max_tasks)
    plan["summary"] = f"{plan['summary']} (planner fallback)"
    return plan


# ---------------------------------------------------------------------------
# Result compression / prompts
# ---------------------------------------------------------------------------


def shrink(value: Any, limit: int = 1600, depth: int = 0) -> Any:
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "…[truncated]"
    if depth >= 4:
        return str(value)[:limit]
    if isinstance(value, list):
        items = [shrink(item, limit, depth + 1) for item in value[:20]]
        if len(value) > 20:
            items.append(f"…[{len(value) - 20} more items]")
        return items
    if isinstance(value, dict):
        clipped: Dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 30:
                clipped["…"] = f"{len(value) - 30} more keys"
                break
            clipped[str(key)] = shrink(item, limit, depth + 1)
        return clipped
    return value


def compress_result(result: ToolResult) -> Dict[str, Any]:
    return {
        "success": result.success,
        "status": result.status.value,
        "result": shrink(_native(result.result)),
        "error": _native(result.error) if result.error else None,
    }


def modified_paths(definition: Optional[ToolDefinition], result: ToolResult) -> List[str]:
    if definition is None or result.status.value != "ok":
        return []
    payload = result.result
    if not isinstance(payload, dict):
        return []
    paths: List[str] = []
    for key in ("path", "destination", "new_path"):
        value = payload.get(key)
        if isinstance(value, str) and value and value not in paths:
            paths.append(value)
    for key in ("files", "restored", "staged"):
        value = payload.get(key)
        if isinstance(value, list):
            for item in value:
                candidate = item.get("path") if isinstance(item, dict) else item
                if isinstance(candidate, str) and candidate and candidate not in paths:
                    paths.append(candidate)
    return paths


def format_steps(steps: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for step in steps[-8:]:
        kind = step.get("kind")
        if kind == "tool":
            try:
                args_text = json.dumps(step.get("arguments", {}), ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                args_text = "{}"
            try:
                result_text = json.dumps(step.get("result"), ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                result_text = str(step.get("result"))
            lines.append(f"- {step.get('tool_name')}({args_text[:300]}) -> success={step.get('success')} result={result_text[:1400]}")
        else:
            lines.append(f"- {kind}: {str(step.get('text', ''))[:400]}")
    return "\n".join(lines) if lines else "(none yet)"


def dep_context(state: Dict[str, Any], task: Dict[str, Any]) -> str:
    parts: List[str] = []
    budget = 2500
    for tid in state.get("task_order", []):
        if tid == task.get("id"):
            continue
        other = (state.get("tasks") or {}).get(tid, {})
        if other.get("status") == "done" and other.get("result"):
            part = f"[{tid}] {other.get('title')} ({other.get('agent')}):\n{other['result'][:900]}"
            if len(part) > budget:
                break
            parts.append(part)
            budget -= len(part)
    return "\n\n".join(parts) if parts else "(no completed dependency tasks yet)"


def build_agent_prompts(profile: Any, state: Dict[str, Any], task: Dict[str, Any], selected: List[ToolDefinition], steps: List[Dict[str, Any]], step_no: int) -> Tuple[str, str]:
    tool_lines = "\n".join(f"- {tool_signature(definition)} — {definition.description[:170]}" for definition in selected) or "(no tools available)"
    system = (
        f"You are the {profile.name} in a local AI harness. {profile.description}\n"
        f"Workspace root: {state['workspace']}\n"
        "You act ONLY through the tools listed below; only these tools are authorized for this task.\n"
        f"Available tools:\n{tool_lines}\n\n"
        "Respond with ONLY a JSON object (no markdown, no prose outside the JSON) in this shape:\n"
        '{"thought": "brief reasoning", "done": false, "summary": "", "calls": [{"tool_name": "tool_name", "arguments": {}}]}\n'
        "Rules:\n"
        "- At most 3 tool calls per reply; arguments must match the tool signature; paths are workspace-relative.\n"
        "- Never invent tool output. After tool results appear, either call tools again or finish with done=true.\n"
        "- When done=true, put the final, factual result in \"summary\" and leave calls empty.\n"
        "- If a tool fails or the task is impossible, finish with done=true and explain what happened.\n"
        "- Read files before editing them and preserve unrelated content."
    )
    user = (
        f"Original user request:\n{state['request'][:3000]}\n\n"
        f"Current task [{task['id']}]: {task['title']} (agent: {task['agent']})\n"
        f"{task['description'][:2000]}\n"
        f"Expected output: {task.get('expected_output') or 'A clear, factual result.'}\n\n"
        f"Results from earlier tasks:\n{dep_context(state, task)}\n\n"
        f"Actions and observations so far:\n{format_steps(steps)}\n\n"
        f"This is decision step {step_no} of {profile.max_steps}. Reply with the JSON object now."
    )
    return system, user


async def ask_agent(client: Any, profile: Any, state: Dict[str, Any], task: Dict[str, Any], selected: List[ToolDefinition], steps: List[Dict[str, Any]], step_no: int) -> Decision:
    system, user = build_agent_prompts(profile, state, task, selected, steps, step_no)
    raw = await client.complete(system, user, json_mode=True, max_tokens=1000)
    decision = parse_decision(raw)
    if decision is not None:
        return decision
    retry_user = user + "\n\nYour previous reply could not be parsed as JSON. Reply with ONLY the JSON object, starting with { and ending with }."
    raw2 = await client.complete(system, retry_user, json_mode=True, max_tokens=1000)
    decision = parse_decision(raw2)
    if decision is not None:
        return decision
    text = strip_reasoning(raw2 or raw)[:2000] or "The model did not return a usable decision."
    return Decision(thought="", done=True, summary=text, calls=[])


async def synthesize_final(state: Dict[str, Any], done: List[Dict[str, Any]], failed: List[Dict[str, Any]], client: Any) -> str:
    parts = [f"### {task['title']} ({task['agent']})\n{task['result'][:1500]}" for task in done]
    parts += [f"### NOT COMPLETED: {task['title']} ({task['agent']})\n{task['result'][:500]}" for task in failed]
    fallback = "\n\n".join(f"**{task['title']}** — {task['result']}" for task in done)
    if failed:
        fallback += "\n\n**Not completed:** " + "; ".join(f"{task['title']}: {task['result'][:200]}" for task in failed)
    try:
        system = "You are the Orchestrator Agent. Combine the task results into one concise, factual final answer for the user. Do not invent facts. Mention any failed tasks briefly. Use markdown."
        user = f"User request:\n{state['request'][:2000]}\n\nTask results:\n" + "\n\n".join(parts)
        raw = await client.complete(system, user, json_mode=False, max_tokens=900)
        text = strip_reasoning(raw).strip()
        if text:
            return text
    except Exception:
        pass
    return fallback


# Late-bound runtime references so tests can install a custom policy/executor.
_policy: Optional[PolicyEngine] = None
_executor: Any = None


def get_policy() -> PolicyEngine:
    global _policy
    if _policy is None:
        _policy = PolicyEngine(get_registry())
    return _policy


def get_executor() -> Any:
    global _executor
    if _executor is None:
        from .executor import ToolExecutor

        _executor = ToolExecutor(get_registry(), get_policy())
    return _executor


def set_runtime(policy: Optional[PolicyEngine] = None, executor: Any = None) -> None:
    global _policy, _executor
    if policy is not None:
        _policy = policy
    if executor is not None:
        _executor = executor

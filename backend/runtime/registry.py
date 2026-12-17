"""Central tool registry with dynamic discovery and LangChain adapters."""
from __future__ import annotations

import importlib
import pkgutil
from typing import Any, Callable, Dict, Iterable, List, Optional, Type

from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from .schemas import (
    Permission,
    RiskLevel,
    ToolCategory,
    ToolContext,
    ToolDefinition,
    ToolResult,
)

Handler = Callable[..., Any]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}
        self._discovered = False

    # -- registration ------------------------------------------------------
    def register(
        self,
        *,
        name: str,
        description: str,
        category: ToolCategory,
        permissions: Iterable[Permission],
        risk: RiskLevel,
        input_schema: Type[BaseModel],
        handler: Handler,
        timeout_seconds: float = 30.0,
        modifies_filesystem: bool = False,
        tags: Optional[List[str]] = None,
        overwrite: bool = False,
    ) -> ToolDefinition:
        if name in self._tools and not overwrite:
            raise ValueError(f"Tool already registered: {name}")
        definition = ToolDefinition(
            name=name,
            description=description,
            category=category,
            permissions=list(permissions),
            risk=risk,
            input_schema=input_schema,
            timeout_seconds=timeout_seconds,
            modifies_filesystem=modifies_filesystem,
            tags=tags or [],
            handler=handler,
        )
        self._tools[name] = definition
        return definition

    def tool(
        self,
        *,
        name: str,
        description: str,
        category: ToolCategory,
        permissions: Iterable[Permission],
        risk: RiskLevel,
        input_schema: Type[BaseModel],
        timeout_seconds: float = 30.0,
        modifies_filesystem: bool = False,
        tags: Optional[List[str]] = None,
    ) -> Callable[[Handler], Handler]:
        def decorator(handler: Handler) -> Handler:
            self.register(
                name=name,
                description=description,
                category=category,
                permissions=permissions,
                risk=risk,
                input_schema=input_schema,
                handler=handler,
                timeout_seconds=timeout_seconds,
                modifies_filesystem=modifies_filesystem,
                tags=tags,
            )
            return handler

        return decorator

    # -- discovery ---------------------------------------------------------
    def discover(self, package: str = "backend.runtime.tools") -> "ToolRegistry":
        if self._discovered or getattr(self, "_discovering", False):
            return self
        self._discovering = True
        try:
            pkg = importlib.import_module(package)
            for module in pkgutil.iter_modules(pkg.__path__, prefix=f"{package}."):
                if module.name.rsplit(".", 1)[-1].startswith("_"):
                    continue
                importlib.import_module(module.name)
        except ImportError:
            pass
        finally:
            self._discovering = False
            self._discovered = True
        return self

    # -- lookup ------------------------------------------------------------
    def get(self, name: str) -> Optional[ToolDefinition]:
        return self._tools.get(name)

    def require(self, name: str) -> ToolDefinition:
        definition = self._tools.get(name)
        if definition is None:
            raise KeyError(f"Unknown tool: {name}")
        return definition

    def list(self, category: Optional[ToolCategory] = None) -> List[ToolDefinition]:
        items = list(self._tools.values())
        if category is not None:
            items = [item for item in items if item.category == category]
        return sorted(items, key=lambda item: (item.category.value, item.name))

    def names(self) -> List[str]:
        return sorted(self._tools)

    def public_catalog(self) -> List[Dict[str, Any]]:
        return [definition.public_dict() for definition in self.list()]

    # -- LangChain compatibility ------------------------------------------
    def to_langchain_tools(
        self,
        definitions: Iterable[ToolDefinition],
        ctx: ToolContext,
        executor: Any,
    ) -> List[StructuredTool]:
        """Wrap registry tools as LangChain StructuredTools backed by the runtime.

        This is the only bridge agents get: calling a LangChain tool still goes
        through schema validation, the policy engine, approval checks, audit and
        sandbox execution in ``executor``. It never calls a handler directly.
        """

        def make_call(definition: ToolDefinition) -> StructuredTool:
            async def _run(**kwargs: Any) -> str:
                result: ToolResult = await executor.execute(
                    definition.name, kwargs, ctx
                )
                return result.model_dump_json()

            return StructuredTool.from_function(
                coroutine=_run,
                name=definition.name,
                description=definition.description,
                args_schema=definition.input_schema,
            )

        return [make_call(definition) for definition in definitions]


_registry = ToolRegistry()


def get_registry() -> ToolRegistry:
    """Return the process-wide registry, discovering tool modules once."""
    return _registry.discover()


def reset_registry_for_tests() -> ToolRegistry:
    global _registry
    _registry = ToolRegistry()
    return _registry

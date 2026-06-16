"""BaseAgent abstract class.

All agents are async generators: they yield AgentEvent objects that the
gRPC handler converts to protobuf stream messages.  This keeps agents
free of gRPC concerns and easy to unit-test.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import structlog

from src.agents.events import (
    AgentEvent,
    AgentKind,
    ChunkEvent,
    CompleteEvent,
    ErrorEvent,
    ThinkingEvent,
    ToolCallCompleteEvent,
    ToolCallFailedEvent,
    ToolCallStartEvent,
)

if TYPE_CHECKING:
    from src.mcp_servers.registry import MCPRegistry

log = structlog.get_logger(__name__)


class BaseAgent(ABC):
    """Abstract base for all agents in the pipeline."""

    kind: AgentKind  # subclasses set this as a class variable

    def __init__(self, registry: "MCPRegistry") -> None:
        self._registry = registry
        self._tools_called: list[str] = []

    # ── Public entry point ────────────────────────────────────────────────────

    @abstractmethod
    async def run(self, **kwargs: Any) -> AsyncIterator[AgentEvent]:
        """Run the agent and yield events.

        Subclasses implement this as an async generator.
        """
        ...  # pragma: no cover

    # ── Protected helpers ─────────────────────────────────────────────────────

    async def _call_tool(
        self,
        server: str,
        tool: str,
        arguments: dict[str, Any],
        *,
        summary_key: str | None = None,
        timeout: float = 120.0,
    ) -> tuple[Any, AsyncIterator[AgentEvent]]:
        """Call an MCP tool and return (result, event_stream).

        Callers ``async for`` the event stream first, then use the result.
        Since Python can't yield inside a non-generator helper, this method
        returns events as a list instead of a sub-generator.
        """
        raise NotImplementedError  # pragma: no cover

    async def _tool(
        self,
        server: str,
        tool: str,
        arguments: dict[str, Any],
        *,
        timeout: float = 120.0,
    ) -> Any:
        """Call an MCP tool, yield ToolCall events via the generator context,
        and return the result data.

        NOTE: this is a coroutine that returns a value.  The surrounding
        ``run()`` generator must yield ToolCallStartEvent / ToolCallCompleteEvent
        itself — see _tool_call_events() for the wrapper pattern.
        """
        self._tools_called.append(f"{server}.{tool}")
        result = await self._registry.call(server, tool, arguments, timeout=timeout)
        return result

    def _thinking(self, thought: str, confidence: float = 1.0) -> ThinkingEvent:
        return ThinkingEvent(agent=self.kind, thought=thought, confidence=confidence)

    def _chunk(self, text: str) -> ChunkEvent:
        return ChunkEvent(chunk=text)

    def _complete(self, content: str, confidence: float = 1.0) -> CompleteEvent:
        return CompleteEvent(
            full_content=content,
            confidence=confidence,
            agent_kind=self.kind,
            tools_called=list(self._tools_called),
        )

    def _error(self, message: str, code: str = "INTERNAL") -> ErrorEvent:
        return ErrorEvent(message=message, code=code)

    def _tool_start(self, server: str, tool: str, args: dict[str, Any]) -> ToolCallStartEvent:
        return ToolCallStartEvent(tool_name=tool, mcp_server=server, arguments=args)

    def _tool_done(self, server: str, tool: str, summary: str) -> ToolCallCompleteEvent:
        return ToolCallCompleteEvent(tool_name=tool, mcp_server=server, result_summary=summary)

    def _tool_fail(self, server: str, tool: str, error: str) -> ToolCallFailedEvent:
        return ToolCallFailedEvent(tool_name=tool, mcp_server=server, error=error)

"""Agent event dataclasses.

Agents yield these events; gRPC handlers translate them to protobuf messages.
Keeping agents free of gRPC/protobuf makes them independently testable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AgentKind(str, Enum):
    ORCHESTRATOR = "orchestrator"
    TRANSCRIPTION = "transcription"
    VISION = "vision"
    REPORT = "report"


@dataclass
class ThinkingEvent:
    agent: AgentKind
    thought: str
    confidence: float = 1.0


@dataclass
class ToolCallStartEvent:
    tool_name: str
    mcp_server: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCallCompleteEvent:
    tool_name: str
    mcp_server: str
    result_summary: str


@dataclass
class ToolCallFailedEvent:
    tool_name: str
    mcp_server: str
    error: str


@dataclass
class ChunkEvent:
    chunk: str


@dataclass
class ClarificationEvent:
    clarification_id: str
    question: str
    options: list[str]
    confidence: float


@dataclass
class CompleteEvent:
    full_content: str
    confidence: float
    agent_kind: AgentKind
    tools_called: list[str] = field(default_factory=list)
    generated_files: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ErrorEvent:
    message: str
    code: str = "INTERNAL"


# Union alias used in type hints
AgentEvent = (
    ThinkingEvent
    | ToolCallStartEvent
    | ToolCallCompleteEvent
    | ToolCallFailedEvent
    | ChunkEvent
    | ClarificationEvent
    | CompleteEvent
    | ErrorEvent
)

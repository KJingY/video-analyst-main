from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
import grpc.aio
import structlog

from generated import chat_service_pb2, chat_service_pb2_grpc  # type: ignore[import]

from src.agents.events import (
    AgentKind,
    ChunkEvent,
    ClarificationEvent,
    CompleteEvent,
    ErrorEvent,
    ThinkingEvent,
    ToolCallCompleteEvent,
    ToolCallFailedEvent,
    ToolCallStartEvent,
)
from src.database.repositories import (
    CreateMessageParams,
    MessageRepository,
    SessionRepository,
)

if TYPE_CHECKING:
    from src.agents.orchestrator import Orchestrator
    from src.core.config import Settings
    from src.database.connection import Database

log = structlog.get_logger(__name__)


# ── protobuf helpers ──────────────────────────────────────────────────────────

def _pb_pagination(total: int, page: int, page_size: int) -> object:
    from generated import common_pb2  # type: ignore[import]
    import math

    total_pages = math.ceil(total / page_size) if page_size else 1
    return common_pb2.PaginationResponse(
        page=page, page_size=page_size,
        total_items=total, total_pages=total_pages,
        has_next=page < total_pages, has_prev=page > 1,
    )


def _session_to_pb(record: object) -> chat_service_pb2.Session:
    from datetime import timezone
    from google.protobuf.timestamp_pb2 import Timestamp  # type: ignore[import]

    def _ts(dt_str: str | None) -> Timestamp:
        ts = Timestamp()
        if dt_str:
            from datetime import datetime
            dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            ts.FromDatetime(dt.replace(tzinfo=timezone.utc))
        return ts

    return chat_service_pb2.Session(
        id=record.id, title=record.title,
        video_id=record.video_id or "",
        message_count=record.message_count,
        created_at=_ts(record.created_at),
        updated_at=_ts(record.updated_at),
    )


def _message_to_pb(record: object) -> chat_service_pb2.Message:
    from datetime import timezone
    from google.protobuf.timestamp_pb2 import Timestamp  # type: ignore[import]

    def _ts(dt_str: str | None) -> Timestamp:
        ts = Timestamp()
        if dt_str:
            from datetime import datetime
            dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            ts.FromDatetime(dt.replace(tzinfo=timezone.utc))
        return ts

    role_map = {
        "user": chat_service_pb2.MESSAGE_ROLE_USER,
        "assistant": chat_service_pb2.MESSAGE_ROLE_ASSISTANT,
        "system": chat_service_pb2.MESSAGE_ROLE_SYSTEM,
    }
    meta = chat_service_pb2.MessageMeta(
        agent_used=chat_service_pb2.AGENT_TYPE_ORCHESTRATOR,
        tools_called=record.tools_called,
        confidence=record.confidence or 0.0,
        was_clarification=record.was_clarification,
    )
    return chat_service_pb2.Message(
        id=record.id, session_id=record.session_id,
        role=role_map.get(record.role, chat_service_pb2.MESSAGE_ROLE_UNSPECIFIED),
        content=record.content, meta=meta,
        created_at=_ts(record.created_at),
    )


_AGENT_KIND_MAP = {
    AgentKind.ORCHESTRATOR:  chat_service_pb2.AGENT_TYPE_ORCHESTRATOR,
    AgentKind.TRANSCRIPTION: chat_service_pb2.AGENT_TYPE_TRANSCRIPTION,
    AgentKind.VISION:        chat_service_pb2.AGENT_TYPE_VISION,
    AgentKind.REPORT:        chat_service_pb2.AGENT_TYPE_REPORT,
}


def _agent_pb(kind: AgentKind) -> int:
    return _AGENT_KIND_MAP.get(kind, chat_service_pb2.AGENT_TYPE_ORCHESTRATOR)


# ── Event -> protobuf translation ─────────────────────────────────────────────

def _event_to_pb(event: object) -> chat_service_pb2.ChatResponseEvent | None:
    if isinstance(event, ThinkingEvent):
        return chat_service_pb2.ChatResponseEvent(
            thinking=chat_service_pb2.AgentThinkingEvent(
                agent=_agent_pb(event.agent),
                thought=event.thought,
                confidence=event.confidence,
            )
        )
    if isinstance(event, ChunkEvent):
        return chat_service_pb2.ChatResponseEvent(
            chunk=chat_service_pb2.ContentChunkEvent(chunk=event.chunk)
        )
    if isinstance(event, ToolCallStartEvent):
        return chat_service_pb2.ChatResponseEvent(
            tool_call=chat_service_pb2.ToolCallEvent(
                tool_name=event.tool_name,
                mcp_server=event.mcp_server,
                phase=chat_service_pb2.ToolCallEvent.TOOL_PHASE_STARTING,
            )
        )
    if isinstance(event, ToolCallCompleteEvent):
        return chat_service_pb2.ChatResponseEvent(
            tool_call=chat_service_pb2.ToolCallEvent(
                tool_name=event.tool_name,
                mcp_server=event.mcp_server,
                phase=chat_service_pb2.ToolCallEvent.TOOL_PHASE_COMPLETED,
                result_summary=event.result_summary,
            )
        )
    if isinstance(event, ToolCallFailedEvent):
        return chat_service_pb2.ChatResponseEvent(
            tool_call=chat_service_pb2.ToolCallEvent(
                tool_name=event.tool_name,
                mcp_server=event.mcp_server,
                phase=chat_service_pb2.ToolCallEvent.TOOL_PHASE_FAILED,
                result_summary=event.error,
            )
        )
    if isinstance(event, ClarificationEvent):
        return chat_service_pb2.ChatResponseEvent(
            clarification=chat_service_pb2.ClarificationRequestEvent(
                clarification_id=event.clarification_id,
                question=event.question,
                options=event.options,
                confidence=event.confidence,
            )
        )
    if isinstance(event, ErrorEvent):
        from generated import common_pb2  # type: ignore[import]
        return chat_service_pb2.ChatResponseEvent(
            error=chat_service_pb2.ErrorEvent(
                error=common_pb2.Error(code=event.code, message=event.message)
            )
        )
    # CompleteEvent is handled by the caller
    return None


class ChatServiceHandler(chat_service_pb2_grpc.ChatServiceServicer):
    """Implements ChatService with full agent orchestration (Phase 4)."""

    def __init__(self, db: "Database", settings: "Settings") -> None:
        self._db = db
        self._sessions = SessionRepository(db)
        self._messages = MessageRepository(db)
        self._settings = settings
        self._orchestrator: "Orchestrator | None" = None

    def _get_orchestrator(self) -> "Orchestrator":
        if self._orchestrator is None:
            from src.agents.orchestrator import Orchestrator
            from src.database.repositories.video_repo import VideoRepository
            from src.mcp_servers.registry import MCPRegistry

            registry = MCPRegistry()
            videos = VideoRepository(self._db)
            self._orchestrator = Orchestrator(registry, self._settings, videos)
        return self._orchestrator

    # ── Session lifecycle ─────────────────────────────────────────────────────

    async def CreateSession(self, request, context):
        structlog.contextvars.bind_contextvars(video_id=request.video_id)
        session = await self._sessions.create(
            id=str(uuid.uuid4()),
            title=request.title or "New Session",
            video_id=request.video_id or None,
        )
        log.info("session_created", session_id=session.id)
        return chat_service_pb2.CreateSessionResponse(session=_session_to_pb(session))

    async def ListSessions(self, request, context):
        page = request.pagination.page or 1
        page_size = request.pagination.page_size or 20
        records, total = await self._sessions.list(page=page, page_size=page_size)
        return chat_service_pb2.ListSessionsResponse(
            sessions=[_session_to_pb(r) for r in records],
            pagination=_pb_pagination(total, page, page_size),
        )

    async def GetSession(self, request, context):
        session = await self._sessions.get(request.session_id)
        return chat_service_pb2.GetSessionResponse(session=_session_to_pb(session))

    async def UpdateSession(self, request, context):
        session = await self._sessions.update_title(request.session_id, request.title)
        return chat_service_pb2.UpdateSessionResponse(session=_session_to_pb(session))

    async def DeleteSession(self, request, context):
        success = await self._sessions.delete(request.session_id)
        return chat_service_pb2.DeleteSessionResponse(success=success)

    # ── Messaging ─────────────────────────────────────────────────────────────

    async def SendMessage(
        self,
        request: chat_service_pb2.SendMessageRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[chat_service_pb2.ChatResponseEvent]:
        structlog.contextvars.bind_contextvars(
            session_id=request.session_id,
            video_id=request.video_id,
        )

        await self._sessions.get(request.session_id)

        await self._messages.create(
            CreateMessageParams(
                id=str(uuid.uuid4()),
                session_id=request.session_id,
                role="user",
                content=request.content,
            )
        )
        await self._sessions.touch(request.session_id)

        # Resolve video_id: request > session-level
        video_id: str | None = request.video_id or None
        if not video_id:
            session = await self._sessions.get(request.session_id)
            video_id = session.video_id or None

        orchestrator = self._get_orchestrator()
        full_content = ""
        tools_called: list[str] = []
        confidence = 0.0
        agent_kind = AgentKind.ORCHESTRATOR
        is_clarification = False

        async for event in orchestrator.handle_message(request.content, video_id):
            pb = _event_to_pb(event)
            if pb is not None:
                yield pb

            if isinstance(event, ChunkEvent):
                full_content += event.chunk
            elif isinstance(event, CompleteEvent):
                full_content = event.full_content
                confidence = event.confidence
                agent_kind = event.agent_kind
                tools_called = event.tools_called
            elif isinstance(event, ClarificationEvent):
                is_clarification = True
                full_content = event.question

        assistant_id = str(uuid.uuid4())
        await self._messages.create(
            CreateMessageParams(
                id=assistant_id,
                session_id=request.session_id,
                role="assistant",
                content=full_content,
                tools_called=tools_called,
                confidence=confidence,
                was_clarification=is_clarification,
            )
        )
        await self._sessions.touch(request.session_id)

        yield chat_service_pb2.ChatResponseEvent(
            complete=chat_service_pb2.MessageCompleteEvent(
                message_id=assistant_id,
                full_content=full_content,
                meta=chat_service_pb2.MessageMeta(
                    agent_used=_agent_pb(agent_kind),
                    tools_called=tools_called,
                    confidence=confidence,
                    was_clarification=is_clarification,
                ),
            )
        )

    async def RespondToClarification(
        self,
        request: chat_service_pb2.RespondToClarificationRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[chat_service_pb2.ChatResponseEvent]:
        structlog.contextvars.bind_contextvars(session_id=request.session_id)

        session = await self._sessions.get(request.session_id)
        video_id: str | None = session.video_id or None

        orchestrator = self._get_orchestrator()
        full_content = ""
        tools_called: list[str] = []
        confidence = 0.0
        agent_kind = AgentKind.ORCHESTRATOR

        async for event in orchestrator.handle_clarification(
            clarification_id=request.clarification_id,
            chosen_option=request.chosen_option,
            free_text=request.free_text,
            video_id=video_id,
        ):
            pb = _event_to_pb(event)
            if pb is not None:
                yield pb

            if isinstance(event, ChunkEvent):
                full_content += event.chunk
            elif isinstance(event, CompleteEvent):
                full_content = event.full_content
                confidence = event.confidence
                agent_kind = event.agent_kind
                tools_called = event.tools_called

        msg_id = str(uuid.uuid4())
        await self._messages.create(
            CreateMessageParams(
                id=msg_id,
                session_id=request.session_id,
                role="assistant",
                content=full_content,
                tools_called=tools_called,
                confidence=confidence,
                was_clarification=True,
            )
        )
        await self._sessions.touch(request.session_id)

        yield chat_service_pb2.ChatResponseEvent(
            complete=chat_service_pb2.MessageCompleteEvent(
                message_id=msg_id,
                full_content=full_content,
                meta=chat_service_pb2.MessageMeta(
                    agent_used=_agent_pb(agent_kind),
                    tools_called=tools_called,
                    confidence=confidence,
                    was_clarification=True,
                ),
            )
        )

    # ── History ───────────────────────────────────────────────────────────────

    async def GetChatHistory(self, request, context):
        page = request.pagination.page or 1
        page_size = request.pagination.page_size or 50
        records, total = await self._messages.list_for_session(
            request.session_id, page=page, page_size=page_size
        )
        return chat_service_pb2.GetChatHistoryResponse(
            messages=[_message_to_pb(r) for r in records],
            pagination=_pb_pagination(total, page, page_size),
        )

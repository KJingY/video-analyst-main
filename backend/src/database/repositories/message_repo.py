from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from src.core.exceptions import NotFoundError

from .base import BaseRepository

if TYPE_CHECKING:
    from ..connection import Database


@dataclass
class MessageRecord:
    id: str
    session_id: str
    role: str  # "user" | "assistant" | "system"
    content: str
    agent_used: str | None
    tools_called: list[str]
    confidence: float | None
    was_clarification: bool
    created_at: str


@dataclass
class CreateMessageParams:
    id: str
    session_id: str
    role: str
    content: str
    agent_used: str | None = None
    tools_called: list[str] = field(default_factory=list)
    confidence: float | None = None
    was_clarification: bool = False


class MessageRepository(BaseRepository):

    async def create(self, params: CreateMessageParams) -> MessageRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO messages
                    (id, session_id, role, content, agent_used,
                     tools_called_json, confidence, was_clarification)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    params.id,
                    params.session_id,
                    params.role,
                    params.content,
                    params.agent_used,
                    json.dumps(params.tools_called),
                    params.confidence,
                    int(params.was_clarification),
                ),
            )
        return await self.get(params.id)

    async def get(self, message_id: str) -> MessageRecord:
        row = await self._db.fetchone(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        )
        if row is None:
            raise NotFoundError("Message", message_id)
        return self._row_to_record(row)

    async def list_for_session(
        self,
        session_id: str,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[MessageRecord], int]:
        offset = (page - 1) * page_size
        rows = await self._db.fetchall(
            """
            SELECT * FROM messages
            WHERE session_id = ?
            ORDER BY created_at ASC
            LIMIT ? OFFSET ?
            """,
            (session_id, page_size, offset),
        )
        total_row = await self._db.fetchone(
            "SELECT COUNT(*) AS n FROM messages WHERE session_id = ?",
            (session_id,),
        )
        total = total_row["n"] if total_row else 0
        return [self._row_to_record(r) for r in rows], total

    @staticmethod
    def _row_to_record(row: object) -> MessageRecord:
        return MessageRecord(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            agent_used=row["agent_used"],
            tools_called=json.loads(row["tools_called_json"] or "[]"),
            confidence=row["confidence"],
            was_clarification=bool(row["was_clarification"]),
            created_at=row["created_at"],
        )

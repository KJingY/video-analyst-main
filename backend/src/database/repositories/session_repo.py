from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.core.exceptions import NotFoundError

from .base import BaseRepository

if TYPE_CHECKING:
    from ..connection import Database


@dataclass
class SessionRecord:
    id: str
    title: str
    video_id: str | None
    message_count: int
    created_at: str
    updated_at: str


class SessionRepository(BaseRepository):

    async def create(
        self,
        *,
        id: str,
        title: str,
        video_id: str | None = None,
    ) -> SessionRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO sessions (id, title, video_id)
                VALUES (?, ?, ?)
                """,
                (id, title, video_id),
            )
        return await self.get(id)

    async def get(self, session_id: str) -> SessionRecord:
        row = await self._db.fetchone(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        )
        if row is None:
            raise NotFoundError("Session", session_id)
        return self._row_to_record(row)

    async def list(
        self, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[SessionRecord], int]:
        offset = (page - 1) * page_size
        rows = await self._db.fetchall(
            "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (page_size, offset),
        )
        total_row = await self._db.fetchone("SELECT COUNT(*) AS n FROM sessions")
        total = total_row["n"] if total_row else 0
        return [self._row_to_record(r) for r in rows], total

    async def update_title(self, session_id: str, title: str) -> SessionRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                "UPDATE sessions SET title = ?, updated_at = datetime('now') WHERE id = ?",
                (title, session_id),
            )
        return await self.get(session_id)

    async def touch(self, session_id: str) -> None:
        """Update updated_at and increment message_count atomically."""
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                UPDATE sessions
                SET message_count = message_count + 1,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (session_id,),
            )

    async def delete(self, session_id: str) -> bool:
        async with self._db.transaction() as conn:
            cursor = await conn.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            )
        return cursor.rowcount > 0

    @staticmethod
    def _row_to_record(row: object) -> SessionRecord:
        return SessionRecord(
            id=row["id"],
            title=row["title"],
            video_id=row["video_id"],
            message_count=row["message_count"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

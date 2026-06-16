from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.core.exceptions import NotFoundError

from .base import BaseRepository

if TYPE_CHECKING:
    from ..connection import Database


@dataclass
class GeneratedFileRecord:
    id: str
    session_id: str | None
    video_id: str | None
    file_type: str  # "pdf" | "pptx"
    filename: str
    absolute_path: str
    file_size_bytes: int
    title: str | None
    created_at: str


class ReportRepository(BaseRepository):

    async def create(
        self,
        *,
        id: str,
        session_id: str | None,
        video_id: str | None,
        file_type: str,
        filename: str,
        absolute_path: str,
        file_size_bytes: int = 0,
        title: str | None = None,
    ) -> GeneratedFileRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO generated_files
                    (id, session_id, video_id, file_type, filename,
                     absolute_path, file_size_bytes, title)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id, session_id, video_id, file_type, filename,
                    absolute_path, file_size_bytes, title,
                ),
            )
        return await self.get(id)

    async def update_size(self, file_id: str, file_size_bytes: int) -> None:
        async with self._db.transaction() as conn:
            await conn.execute(
                "UPDATE generated_files SET file_size_bytes = ? WHERE id = ?",
                (file_size_bytes, file_id),
            )

    async def get(self, file_id: str) -> GeneratedFileRecord:
        row = await self._db.fetchone(
            "SELECT * FROM generated_files WHERE id = ?", (file_id,)
        )
        if row is None:
            raise NotFoundError("GeneratedFile", file_id)
        return self._row_to_record(row)

    async def list(
        self,
        *,
        session_id: str | None = None,
        video_id: str | None = None,
        file_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[GeneratedFileRecord], int]:
        conditions: list[str] = []
        params: list[object] = []
        if session_id is not None:
            conditions.append("session_id = ?")
            params.append(session_id)
        if video_id is not None:
            conditions.append("video_id = ?")
            params.append(video_id)
        if file_type is not None:
            conditions.append("file_type = ?")
            params.append(file_type)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        offset = (page - 1) * page_size

        rows = await self._db.fetchall(
            f"SELECT * FROM generated_files {where} "  # noqa: S608
            f"ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (*params, page_size, offset),
        )
        total_row = await self._db.fetchone(
            f"SELECT COUNT(*) AS n FROM generated_files {where}", tuple(params)  # noqa: S608
        )
        total = total_row["n"] if total_row else 0
        return [self._row_to_record(r) for r in rows], total

    async def delete(self, file_id: str) -> bool:
        async with self._db.transaction() as conn:
            cursor = await conn.execute(
                "DELETE FROM generated_files WHERE id = ?", (file_id,)
            )
        return cursor.rowcount > 0

    async def link_to_message(self, message_id: str, file_id: str) -> None:
        async with self._db.transaction() as conn:
            await conn.execute(
                "INSERT OR IGNORE INTO message_files (message_id, file_id) VALUES (?, ?)",
                (message_id, file_id),
            )

    @staticmethod
    def _row_to_record(row: object) -> GeneratedFileRecord:
        return GeneratedFileRecord(
            id=row["id"],
            session_id=row["session_id"],
            video_id=row["video_id"],
            file_type=row["file_type"],
            filename=row["filename"],
            absolute_path=row["absolute_path"],
            file_size_bytes=row["file_size_bytes"],
            title=row["title"],
            created_at=row["created_at"],
        )

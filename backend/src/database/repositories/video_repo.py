from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from src.core.exceptions import NotFoundError

from .base import BaseRepository

if TYPE_CHECKING:
    from ..connection import Database


def _json_default(obj: Any) -> Any:
    """Coerce numpy / non-native scalars so json.dumps never rejects a payload.

    Vision models (OpenCV, YOLO, EasyOCR, torch) return numpy ints/floats/arrays.
    A single numpy ``intc`` anywhere in the result would otherwise raise
    ``TypeError: Object of type intc is not JSON serializable`` and silently
    drop the entire analysis write.
    """
    # numpy scalars expose .item(); arrays expose .tolist().
    item = getattr(obj, "item", None)
    if callable(item):
        try:
            return obj.item()
        except (ValueError, TypeError):
            pass
    tolist = getattr(obj, "tolist", None)
    if callable(tolist):
        return obj.tolist()
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    if isinstance(obj, bytes):
        return obj.decode("utf-8", "replace")
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _dumps(obj: Any) -> str:
    return json.dumps(obj, default=_json_default)


@dataclass
class VideoRecord:
    id: str
    filename: str
    absolute_path: str
    file_size_bytes: int
    duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    codec: str | None
    mime_type: str
    analysis_status: str
    uploaded_at: str
    analyzed_at: str | None


@dataclass
class AnalysisResultRecord:
    id: str
    video_id: str
    analysis_type: str
    result: Any  # Deserialised JSON
    created_at: str


class VideoRepository(BaseRepository):

    async def create(
        self,
        *,
        id: str,
        filename: str,
        absolute_path: str,
        file_size_bytes: int,
        mime_type: str = "video/mp4",
        duration_seconds: float | None = None,
        width: int | None = None,
        height: int | None = None,
        fps: float | None = None,
        codec: str | None = None,
    ) -> VideoRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO videos
                    (id, filename, absolute_path, file_size_bytes, mime_type,
                     duration_seconds, width, height, fps, codec)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id, filename, absolute_path, file_size_bytes, mime_type,
                    duration_seconds, width, height, fps, codec,
                ),
            )
        return await self.get(id)

    async def get(self, video_id: str) -> VideoRecord:
        row = await self._db.fetchone(
            "SELECT * FROM videos WHERE id = ?", (video_id,)
        )
        if row is None:
            raise NotFoundError("Video", video_id)
        return self._row_to_record(row)

    async def list(
        self, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[VideoRecord], int]:
        offset = (page - 1) * page_size
        rows = await self._db.fetchall(
            "SELECT * FROM videos ORDER BY uploaded_at DESC LIMIT ? OFFSET ?",
            (page_size, offset),
        )
        total_row = await self._db.fetchone("SELECT COUNT(*) AS n FROM videos")
        total = total_row["n"] if total_row else 0
        return [self._row_to_record(r) for r in rows], total

    async def update_status(
        self,
        video_id: str,
        *,
        status: str,
        analyzed_at: str | None = None,
    ) -> VideoRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                "UPDATE videos SET analysis_status = ?, analyzed_at = ? WHERE id = ?",
                (status, analyzed_at, video_id),
            )
        return await self.get(video_id)

    async def update_metadata(
        self,
        video_id: str,
        *,
        duration_seconds: float | None = None,
        width: int | None = None,
        height: int | None = None,
        fps: float | None = None,
        codec: str | None = None,
    ) -> VideoRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                UPDATE videos
                SET duration_seconds = COALESCE(?, duration_seconds),
                    width  = COALESCE(?, width),
                    height = COALESCE(?, height),
                    fps    = COALESCE(?, fps),
                    codec  = COALESCE(?, codec)
                WHERE id = ?
                """,
                (duration_seconds, width, height, fps, codec, video_id),
            )
        return await self.get(video_id)

    async def delete(self, video_id: str) -> bool:
        async with self._db.transaction() as conn:
            cursor = await conn.execute(
                "DELETE FROM videos WHERE id = ?", (video_id,)
            )
        return cursor.rowcount > 0

    # ── Analysis result cache ─────────────────────────────────────────────────

    async def upsert_analysis_result(
        self,
        *,
        id: str,
        video_id: str,
        analysis_type: str,
        result: Any,
    ) -> AnalysisResultRecord:
        async with self._db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO analysis_results (id, video_id, analysis_type, result_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (video_id, analysis_type)
                DO UPDATE SET result_json = excluded.result_json,
                              created_at  = datetime('now')
                """,
                (id, video_id, analysis_type, _dumps(result)),
            )
        return await self.get_analysis_result(video_id, analysis_type)

    async def get_analysis_result(
        self, video_id: str, analysis_type: str
    ) -> AnalysisResultRecord | None:
        row = await self._db.fetchone(
            "SELECT * FROM analysis_results WHERE video_id = ? AND analysis_type = ?",
            (video_id, analysis_type),
        )
        if row is None:
            return None
        return AnalysisResultRecord(
            id=row["id"],
            video_id=row["video_id"],
            analysis_type=row["analysis_type"],
            result=json.loads(row["result_json"]),
            created_at=row["created_at"],
        )

    async def get_all_analysis_results(
        self, video_id: str
    ) -> dict[str, Any]:
        rows = await self._db.fetchall(
            "SELECT analysis_type, result_json FROM analysis_results WHERE video_id = ?",
            (video_id,),
        )
        return {row["analysis_type"]: json.loads(row["result_json"]) for row in rows}

    @staticmethod
    def _row_to_record(row: object) -> VideoRecord:
        return VideoRecord(
            id=row["id"],
            filename=row["filename"],
            absolute_path=row["absolute_path"],
            file_size_bytes=row["file_size_bytes"],
            duration_seconds=row["duration_seconds"],
            width=row["width"],
            height=row["height"],
            fps=row["fps"],
            codec=row["codec"],
            mime_type=row["mime_type"],
            analysis_status=row["analysis_status"],
            uploaded_at=row["uploaded_at"],
            analyzed_at=row["analyzed_at"],
        )

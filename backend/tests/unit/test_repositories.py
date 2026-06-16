"""Unit tests for all four SQLite repository classes.

These tests use a real SQLite database (in-memory via tmp_path) to verify:
  - CRUD operations return correct data
  - Pagination calculations are correct
  - Cascading deletes behave as expected
  - Upsert logic for analysis results works correctly
  - Edge cases (empty pages, not-found) raise appropriate errors
"""

from __future__ import annotations

import uuid

import pytest

from src.core.exceptions import NotFoundError
from src.database.repositories import (
    CreateMessageParams,
    MessageRepository,
    ReportRepository,
    SessionRepository,
    VideoRepository,
)


# ─────────────────────────────────────────────────────────────────────────────
# SessionRepository
# ─────────────────────────────────────────────────────────────────────────────

class TestSessionRepository:

    async def test_create_and_get(self, session_repo: SessionRepository) -> None:
        sid = str(uuid.uuid4())
        session = await session_repo.create(id=sid, title="Test Session")
        assert session.id == sid
        assert session.title == "Test Session"
        assert session.video_id is None
        assert session.message_count == 0

    async def test_get_not_found(self, session_repo: SessionRepository) -> None:
        with pytest.raises(NotFoundError):
            await session_repo.get("nonexistent-id")

    async def test_list_empty(self, session_repo: SessionRepository) -> None:
        records, total = await session_repo.list()
        assert records == []
        assert total == 0

    async def test_list_pagination(self, session_repo: SessionRepository) -> None:
        for i in range(5):
            await session_repo.create(id=str(uuid.uuid4()), title=f"Session {i}")

        page1, total = await session_repo.list(page=1, page_size=3)
        assert total == 5
        assert len(page1) == 3

        page2, _ = await session_repo.list(page=2, page_size=3)
        assert len(page2) == 2

    async def test_update_title(self, session_repo: SessionRepository) -> None:
        sid = str(uuid.uuid4())
        await session_repo.create(id=sid, title="Original")
        updated = await session_repo.update_title(sid, "Renamed")
        assert updated.title == "Renamed"

    async def test_touch_increments_count(self, session_repo: SessionRepository) -> None:
        sid = str(uuid.uuid4())
        await session_repo.create(id=sid, title="Counter Test")
        await session_repo.touch(sid)
        await session_repo.touch(sid)
        session = await session_repo.get(sid)
        assert session.message_count == 2

    async def test_delete(self, session_repo: SessionRepository) -> None:
        sid = str(uuid.uuid4())
        await session_repo.create(id=sid, title="To Delete")
        deleted = await session_repo.delete(sid)
        assert deleted is True
        with pytest.raises(NotFoundError):
            await session_repo.get(sid)

    async def test_delete_nonexistent_returns_false(self, session_repo: SessionRepository) -> None:
        result = await session_repo.delete("ghost-id")
        assert result is False

    async def test_create_with_video_id(
        self, session_repo: SessionRepository, video_repo: VideoRepository
    ) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(
            id=vid, filename="test.mp4", absolute_path="/tmp/test.mp4",
            file_size_bytes=1000,
        )
        sid = str(uuid.uuid4())
        session = await session_repo.create(id=sid, title="Video Session", video_id=vid)
        assert session.video_id == vid


# ─────────────────────────────────────────────────────────────────────────────
# MessageRepository
# ─────────────────────────────────────────────────────────────────────────────

class TestMessageRepository:

    async def _make_session(self, session_repo: SessionRepository) -> str:
        sid = str(uuid.uuid4())
        await session_repo.create(id=sid, title="Test")
        return sid

    async def test_create_and_get(
        self, session_repo: SessionRepository, message_repo: MessageRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        mid = str(uuid.uuid4())
        msg = await message_repo.create(
            CreateMessageParams(id=mid, session_id=sid, role="user", content="Hello")
        )
        assert msg.id == mid
        assert msg.role == "user"
        assert msg.content == "Hello"
        assert msg.tools_called == []
        assert msg.was_clarification is False

    async def test_get_not_found(self, message_repo: MessageRepository) -> None:
        with pytest.raises(NotFoundError):
            await message_repo.get("ghost")

    async def test_list_for_session_ordered(
        self, session_repo: SessionRepository, message_repo: MessageRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        for i, role in enumerate(["user", "assistant", "user"]):
            await message_repo.create(
                CreateMessageParams(
                    id=str(uuid.uuid4()),
                    session_id=sid,
                    role=role,
                    content=f"Message {i}",
                )
            )
        messages, total = await message_repo.list_for_session(sid)
        assert total == 3
        assert messages[0].content == "Message 0"
        assert messages[2].content == "Message 2"

    async def test_list_pagination(
        self, session_repo: SessionRepository, message_repo: MessageRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        for i in range(10):
            await message_repo.create(
                CreateMessageParams(
                    id=str(uuid.uuid4()), session_id=sid, role="user", content=str(i)
                )
            )
        page1, total = await message_repo.list_for_session(sid, page=1, page_size=4)
        assert total == 10
        assert len(page1) == 4

    async def test_tools_called_serialisation(
        self, session_repo: SessionRepository, message_repo: MessageRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        tools = ["transcribe_video", "extract_speakers"]
        msg = await message_repo.create(
            CreateMessageParams(
                id=str(uuid.uuid4()), session_id=sid, role="assistant",
                content="Done", tools_called=tools,
            )
        )
        assert msg.tools_called == tools

    async def test_cascade_delete_with_session(
        self, session_repo: SessionRepository, message_repo: MessageRepository, db
    ) -> None:
        sid = await self._make_session(session_repo)
        await message_repo.create(
            CreateMessageParams(id=str(uuid.uuid4()), session_id=sid, role="user", content="Hi")
        )
        await session_repo.delete(sid)
        messages, total = await message_repo.list_for_session(sid)
        assert total == 0


# ─────────────────────────────────────────────────────────────────────────────
# VideoRepository
# ─────────────────────────────────────────────────────────────────────────────

class TestVideoRepository:

    async def test_create_and_get(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        record = await video_repo.create(
            id=vid,
            filename="clip.mp4",
            absolute_path="/data/clip.mp4",
            file_size_bytes=50_000_000,
            duration_seconds=60.5,
            width=1920,
            height=1080,
            fps=30.0,
            codec="h264",
        )
        assert record.id == vid
        assert record.filename == "clip.mp4"
        assert record.analysis_status == "pending"
        assert record.duration_seconds == pytest.approx(60.5)

    async def test_get_not_found(self, video_repo: VideoRepository) -> None:
        with pytest.raises(NotFoundError):
            await video_repo.get("ghost")

    async def test_update_status(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="v.mp4", absolute_path="/v.mp4", file_size_bytes=1)
        updated = await video_repo.update_status(vid, status="completed", analyzed_at="2026-06-15T12:00:00")
        assert updated.analysis_status == "completed"
        assert updated.analyzed_at is not None

    async def test_update_metadata(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="v.mp4", absolute_path="/v.mp4", file_size_bytes=1)
        updated = await video_repo.update_metadata(vid, duration_seconds=42.0, width=1280, height=720)
        assert updated.duration_seconds == pytest.approx(42.0)
        assert updated.width == 1280

    async def test_delete(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="del.mp4", absolute_path="/del.mp4", file_size_bytes=1)
        assert await video_repo.delete(vid) is True
        with pytest.raises(NotFoundError):
            await video_repo.get(vid)

    async def test_list_pagination(self, video_repo: VideoRepository) -> None:
        for i in range(7):
            await video_repo.create(
                id=str(uuid.uuid4()), filename=f"{i}.mp4",
                absolute_path=f"/{i}.mp4", file_size_bytes=i,
            )
        page1, total = await video_repo.list(page=1, page_size=5)
        assert total == 7
        assert len(page1) == 5

    async def test_analysis_result_upsert(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="v.mp4", absolute_path="/v.mp4", file_size_bytes=1)

        result_v1 = {"transcript": "hello world"}
        await video_repo.upsert_analysis_result(
            id=str(uuid.uuid4()), video_id=vid, analysis_type="transcription", result=result_v1
        )
        fetched = await video_repo.get_analysis_result(vid, "transcription")
        assert fetched is not None
        assert fetched.result == result_v1

        # Upsert should overwrite.
        result_v2 = {"transcript": "updated"}
        await video_repo.upsert_analysis_result(
            id=str(uuid.uuid4()), video_id=vid, analysis_type="transcription", result=result_v2
        )
        fetched2 = await video_repo.get_analysis_result(vid, "transcription")
        assert fetched2.result == result_v2

    async def test_get_all_analysis_results(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="v.mp4", absolute_path="/v.mp4", file_size_bytes=1)
        for t in ("transcription", "ocr"):
            await video_repo.upsert_analysis_result(
                id=str(uuid.uuid4()), video_id=vid, analysis_type=t, result={"data": t}
            )
        all_results = await video_repo.get_all_analysis_results(vid)
        assert set(all_results.keys()) == {"transcription", "ocr"}

    async def test_analysis_result_not_found_returns_none(self, video_repo: VideoRepository) -> None:
        vid = str(uuid.uuid4())
        await video_repo.create(id=vid, filename="v.mp4", absolute_path="/v.mp4", file_size_bytes=1)
        result = await video_repo.get_analysis_result(vid, "transcription")
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# ReportRepository
# ─────────────────────────────────────────────────────────────────────────────

class TestReportRepository:

    async def _make_session(self, session_repo: SessionRepository) -> str:
        sid = str(uuid.uuid4())
        await session_repo.create(id=sid, title="S")
        return sid

    async def test_create_and_get(
        self, report_repo: ReportRepository, session_repo: SessionRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        fid = str(uuid.uuid4())
        record = await report_repo.create(
            id=fid, session_id=sid, video_id=None,
            file_type="pdf", filename="report.pdf",
            absolute_path="/out/report.pdf", file_size_bytes=12_000,
            title="My Report",
        )
        assert record.id == fid
        assert record.file_type == "pdf"
        assert record.title == "My Report"

    async def test_get_not_found(self, report_repo: ReportRepository) -> None:
        with pytest.raises(NotFoundError):
            await report_repo.get("ghost")

    async def test_list_by_session(
        self, report_repo: ReportRepository, session_repo: SessionRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        for ext in ("pdf", "pptx", "pdf"):
            await report_repo.create(
                id=str(uuid.uuid4()), session_id=sid, video_id=None,
                file_type=ext, filename=f"r.{ext}",
                absolute_path=f"/r.{ext}", file_size_bytes=1,
            )
        records, total = await report_repo.list(session_id=sid)
        assert total == 3

    async def test_list_filter_by_type(
        self, report_repo: ReportRepository, session_repo: SessionRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        for ext in ("pdf", "pptx"):
            await report_repo.create(
                id=str(uuid.uuid4()), session_id=sid, video_id=None,
                file_type=ext, filename=f"r.{ext}",
                absolute_path=f"/r.{ext}", file_size_bytes=1,
            )
        pdfs, total = await report_repo.list(session_id=sid, file_type="pdf")
        assert total == 1
        assert pdfs[0].file_type == "pdf"

    async def test_delete(
        self, report_repo: ReportRepository, session_repo: SessionRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        fid = str(uuid.uuid4())
        await report_repo.create(
            id=fid, session_id=sid, video_id=None,
            file_type="pdf", filename="del.pdf",
            absolute_path="/del.pdf", file_size_bytes=1,
        )
        assert await report_repo.delete(fid) is True
        with pytest.raises(NotFoundError):
            await report_repo.get(fid)

    async def test_update_size(
        self, report_repo: ReportRepository, session_repo: SessionRepository
    ) -> None:
        sid = await self._make_session(session_repo)
        fid = str(uuid.uuid4())
        await report_repo.create(
            id=fid, session_id=sid, video_id=None,
            file_type="pptx", filename="slides.pptx",
            absolute_path="/slides.pptx", file_size_bytes=0,
        )
        await report_repo.update_size(fid, 88_000)
        record = await report_repo.get(fid)
        assert record.file_size_bytes == 88_000

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING

import aiofiles
import grpc
import grpc.aio
import structlog

from generated import video_service_pb2, video_service_pb2_grpc  # type: ignore[import]

from src.core.exceptions import InvalidInputError
from src.database.repositories import VideoRepository

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.connection import Database

log = structlog.get_logger(__name__)


def _video_to_pb(record: object) -> video_service_pb2.VideoMetadata:
    from google.protobuf.timestamp_pb2 import Timestamp
    from datetime import datetime, timezone

    def _ts(dt_str: str | None) -> Timestamp:
        ts = Timestamp()
        if dt_str:
            dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            ts.FromDatetime(dt.replace(tzinfo=timezone.utc))
        return ts

    status_map = {
        "pending":     video_service_pb2.ANALYSIS_STATUS_PENDING,
        "in_progress": video_service_pb2.ANALYSIS_STATUS_IN_PROGRESS,
        "completed":   video_service_pb2.ANALYSIS_STATUS_COMPLETED,
        "failed":      video_service_pb2.ANALYSIS_STATUS_FAILED,
        "cached":      video_service_pb2.ANALYSIS_STATUS_CACHED,
    }

    return video_service_pb2.VideoMetadata(
        id=record.id,
        filename=record.filename,
        absolute_path=record.absolute_path,
        file_size_bytes=record.file_size_bytes,
        duration_seconds=record.duration_seconds or 0.0,
        width=record.width or 0,
        height=record.height or 0,
        fps=record.fps or 0.0,
        codec=record.codec or "",
        mime_type=record.mime_type,
        analysis_status=status_map.get(record.analysis_status, video_service_pb2.ANALYSIS_STATUS_UNSPECIFIED),
        uploaded_at=_ts(record.uploaded_at),
        analyzed_at=_ts(record.analyzed_at),
    )


def _pb_pagination(total: int, page: int, page_size: int) -> object:
    from generated import common_pb2  # type: ignore[import]
    import math

    total_pages = math.ceil(total / page_size) if page_size else 1
    return common_pb2.PaginationResponse(
        page=page,
        page_size=page_size,
        total_items=total,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1,
    )


class VideoServiceHandler(video_service_pb2_grpc.VideoServiceServicer):
    """Implements VideoService.

    Phase 2: Upload, CRUD, and status management are fully functional.
    StartAnalysis / WatchAnalysisProgress are stubs; real pipeline arrives in Phase 3.
    """

    def __init__(self, db: "Database", settings: "Settings") -> None:
        self._videos = VideoRepository(db)
        self._settings = settings

    # ── Upload ────────────────────────────────────────────────────────────────

    async def UploadVideo(
        self,
        request_iterator: AsyncIterator[video_service_pb2.UploadVideoRequest],
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.UploadVideoResponse:
        """Receives a client-streaming upload.

        Protocol: first message MUST have the `metadata` field set;
        all subsequent messages carry raw `chunk` bytes.
        """
        meta: video_service_pb2.VideoUploadMetadata | None = None
        video_id = str(uuid.uuid4())
        dest_path: Path | None = None
        total_bytes = 0

        async for request in request_iterator:
            which = request.WhichOneof("payload")

            if which == "metadata":
                if meta is not None:
                    await context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "Received duplicate metadata frame.",
                    )
                meta = request.metadata
                if meta.mime_type not in self._settings.allowed_mime_types:
                    raise InvalidInputError(
                        f"Unsupported MIME type '{meta.mime_type}'. "
                        f"Allowed: {self._settings.allowed_mime_types}"
                    )
                if meta.file_size_bytes > self._settings.max_upload_size_bytes:
                    raise InvalidInputError(
                        f"File too large ({meta.file_size_bytes} bytes). "
                        f"Max: {self._settings.max_upload_size_bytes} bytes"
                    )
                dest_path = self._settings.upload_dir / video_id / meta.filename
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                log.info("upload_started", video_id=video_id, filename=meta.filename)

            elif which == "chunk":
                if meta is None or dest_path is None:
                    await context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "Received chunk before metadata frame.",
                    )
                async with aiofiles.open(dest_path, "ab") as f:
                    await f.write(request.chunk)
                total_bytes += len(request.chunk)

        if meta is None or dest_path is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "No data received.")

        log.info("upload_complete", video_id=video_id, bytes=total_bytes)

        record = await self._videos.create(
            id=video_id,
            filename=meta.filename,
            absolute_path=str(dest_path),
            file_size_bytes=total_bytes,
            mime_type=meta.mime_type,
        )

        return video_service_pb2.UploadVideoResponse(
            video_id=video_id,
            metadata=_video_to_pb(record),
        )

    # ── Read / list / delete ──────────────────────────────────────────────────

    async def GetVideo(
        self,
        request: video_service_pb2.GetVideoRequest,
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.GetVideoResponse:
        record = await self._videos.get(request.video_id)
        return video_service_pb2.GetVideoResponse(metadata=_video_to_pb(record))

    async def ListVideos(
        self,
        request: video_service_pb2.ListVideosRequest,
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.ListVideosResponse:
        page = request.pagination.page or 1
        page_size = request.pagination.page_size or 20
        records, total = await self._videos.list(page=page, page_size=page_size)
        return video_service_pb2.ListVideosResponse(
            videos=[_video_to_pb(r) for r in records],
            pagination=_pb_pagination(total, page, page_size),
        )

    async def DeleteVideo(
        self,
        request: video_service_pb2.DeleteVideoRequest,
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.DeleteVideoResponse:
        success = await self._videos.delete(request.video_id)
        return video_service_pb2.DeleteVideoResponse(success=success)

    # ── Analysis control ──────────────────────────────────────────────────────

    async def StartAnalysis(
        self,
        request: video_service_pb2.StartAnalysisRequest,
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.StartAnalysisResponse:
        """Launch the full analysis pipeline as a background asyncio task."""
        import asyncio
        from src.agents.analysis_pipeline import run_pipeline
        from src.mcp_servers.registry import MCPRegistry

        video = await self._videos.get(request.video_id)

        if video.analysis_status == "completed" and not request.force_rerun:
            log.info("analysis_cache_hit", video_id=request.video_id)
            return video_service_pb2.StartAnalysisResponse(
                analysis_id=f"cached-{request.video_id}",
                was_cached=True,
            )

        analysis_id = str(uuid.uuid4())
        await self._videos.update_status(request.video_id, status="pending")
        log.info("analysis_queued", video_id=request.video_id, analysis_id=analysis_id)

        registry = MCPRegistry()
        asyncio.create_task(
            run_pipeline(
                analysis_id=analysis_id,
                video_id=request.video_id,
                video_path=video.absolute_path,
                registry=registry,
                settings=self._settings,
                videos=self._videos,
            )
        )

        return video_service_pb2.StartAnalysisResponse(
            analysis_id=analysis_id,
            was_cached=False,
        )

    async def WatchAnalysisProgress(
        self,
        request: video_service_pb2.WatchAnalysisProgressRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[video_service_pb2.AnalysisProgressEvent]:
        """Poll in-memory pipeline progress and stream events until done."""
        import asyncio
        from src.agents.analysis_pipeline import get_progress

        status_map = {
            "pending":     video_service_pb2.ANALYSIS_STATUS_PENDING,
            "in_progress": video_service_pb2.ANALYSIS_STATUS_IN_PROGRESS,
            "completed":   video_service_pb2.ANALYSIS_STATUS_COMPLETED,
            "failed":      video_service_pb2.ANALYSIS_STATUS_FAILED,
        }

        # Emit progress events every second until the pipeline finishes
        for _ in range(600):  # max 10 minutes
            progress = get_progress(request.analysis_id)
            if progress:
                yield video_service_pb2.AnalysisProgressEvent(
                    analysis_id=request.analysis_id,
                    stage_name=progress.stage,
                    progress=progress.progress,
                    message=progress.message,
                    status=status_map.get(progress.status, video_service_pb2.ANALYSIS_STATUS_PENDING),
                )
                if progress.status in ("completed", "failed"):
                    return
            else:
                # Pipeline not started yet — emit pending
                video = await self._videos.get(request.video_id)
                yield video_service_pb2.AnalysisProgressEvent(
                    analysis_id=request.analysis_id,
                    stage_name="queued",
                    progress=0.0,
                    message="Waiting for pipeline to start…",
                    status=status_map.get(video.analysis_status, video_service_pb2.ANALYSIS_STATUS_PENDING),
                )
            await asyncio.sleep(1.0)

    async def GetAnalysisResult(
        self,
        request: video_service_pb2.GetAnalysisResultRequest,
        context: grpc.aio.ServicerContext,
    ) -> video_service_pb2.GetAnalysisResultResponse:
        """Returns cached analysis results if available."""
        video = await self._videos.get(request.video_id)

        status_map = {
            "pending":     video_service_pb2.ANALYSIS_STATUS_PENDING,
            "in_progress": video_service_pb2.ANALYSIS_STATUS_IN_PROGRESS,
            "completed":   video_service_pb2.ANALYSIS_STATUS_COMPLETED,
            "failed":      video_service_pb2.ANALYSIS_STATUS_FAILED,
        }

        return video_service_pb2.GetAnalysisResultResponse(
            video_id=request.video_id,
            status=status_map.get(video.analysis_status, video_service_pb2.ANALYSIS_STATUS_PENDING),
        )

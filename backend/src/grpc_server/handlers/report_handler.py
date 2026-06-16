from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
import grpc.aio
import structlog

from generated import report_service_pb2, report_service_pb2_grpc  # type: ignore[import]

from src.database.repositories import ReportRepository

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.connection import Database

log = structlog.get_logger(__name__)


def _file_to_pb(record: object) -> report_service_pb2.ReportMetadata:
    from google.protobuf.timestamp_pb2 import Timestamp
    from datetime import datetime, timezone

    def _ts(dt_str: str | None) -> Timestamp:
        ts = Timestamp()
        if dt_str:
            dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            ts.FromDatetime(dt.replace(tzinfo=timezone.utc))
        return ts

    type_map = {
        "pdf":  report_service_pb2.REPORT_TYPE_PDF,
        "pptx": report_service_pb2.REPORT_TYPE_PPTX,
    }

    return report_service_pb2.ReportMetadata(
        id=record.id,
        session_id=record.session_id or "",
        video_id=record.video_id or "",
        report_type=type_map.get(record.file_type, report_service_pb2.REPORT_TYPE_UNSPECIFIED),
        status=report_service_pb2.REPORT_STATUS_COMPLETED,
        absolute_path=record.absolute_path,
        filename=record.filename,
        file_size_bytes=record.file_size_bytes,
        title=record.title or "",
        created_at=_ts(record.created_at),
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


class ReportServiceHandler(report_service_pb2_grpc.ReportServiceServicer):
    """Implements ReportService.

    Phase 2: CRUD for generated files is fully functional.
    GenerateReport is a stub; real PDF/PPTX generation arrives in Phase 5.
    """

    def __init__(self, db: "Database", settings: "Settings") -> None:
        self._reports = ReportRepository(db)
        self._settings = settings

    async def GenerateReport(
        self,
        request: report_service_pb2.GenerateReportRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[report_service_pb2.GenerateReportEvent]:
        """Phase 5 will implement actual PDF/PPTX rendering.
        Phase 2: emits a progress event and a stub completion record.
        """
        type_ext = {
            report_service_pb2.REPORT_TYPE_PDF:  "pdf",
            report_service_pb2.REPORT_TYPE_PPTX: "pptx",
        }
        ext = type_ext.get(request.report_type, "pdf")
        safe_title = (request.title or "report").replace(" ", "_")[:50]
        filename = f"{safe_title}.{ext}"

        yield report_service_pb2.GenerateReportEvent(
            progress=report_service_pb2.ReportProgressEvent(
                stage="initialising",
                progress=0.1,
                message=f"Report generation not yet implemented (Phase 5). Creating stub record.",
            )
        )

        # Create a DB record so listing and retrieval work.
        file_id = str(uuid.uuid4())
        output_path = self._settings.output_dir / request.session_id / filename
        output_path.parent.mkdir(parents=True, exist_ok=True)

        record = await self._reports.create(
            id=file_id,
            session_id=request.session_id or None,
            video_id=request.video_id or None,
            file_type=ext,
            filename=filename,
            absolute_path=str(output_path),
            file_size_bytes=0,
            title=request.title,
        )

        log.info(
            "report_stub_created",
            report_id=file_id,
            type=ext,
            session_id=request.session_id,
        )

        yield report_service_pb2.GenerateReportEvent(
            complete=report_service_pb2.ReportCompleteEvent(
                report=_file_to_pb(record),
            )
        )

    async def GetReport(
        self,
        request: report_service_pb2.GetReportRequest,
        context: grpc.aio.ServicerContext,
    ) -> report_service_pb2.GetReportResponse:
        record = await self._reports.get(request.report_id)
        file_data = b""
        if request.include_bytes and record.file_size_bytes > 0:
            import aiofiles
            try:
                async with aiofiles.open(record.absolute_path, "rb") as f:
                    file_data = await f.read()
            except OSError:
                pass
        return report_service_pb2.GetReportResponse(
            report=_file_to_pb(record),
            file_data=file_data,
        )

    async def ListReports(
        self,
        request: report_service_pb2.ListReportsRequest,
        context: grpc.aio.ServicerContext,
    ) -> report_service_pb2.ListReportsResponse:
        type_str_map = {
            report_service_pb2.REPORT_TYPE_PDF:  "pdf",
            report_service_pb2.REPORT_TYPE_PPTX: "pptx",
        }
        file_type = type_str_map.get(request.report_type)  # None = all types

        page = request.pagination.page or 1
        page_size = request.pagination.page_size or 20

        records, total = await self._reports.list(
            session_id=request.session_id or None,
            video_id=request.video_id or None,
            file_type=file_type,
            page=page,
            page_size=page_size,
        )
        return report_service_pb2.ListReportsResponse(
            reports=[_file_to_pb(r) for r in records],
            pagination=_pb_pagination(total, page, page_size),
        )

    async def DeleteReport(
        self,
        request: report_service_pb2.DeleteReportRequest,
        context: grpc.aio.ServicerContext,
    ) -> report_service_pb2.DeleteReportResponse:
        success = await self._reports.delete(request.report_id)
        return report_service_pb2.DeleteReportResponse(success=success)

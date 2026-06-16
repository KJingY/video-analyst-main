"""aiohttp HTTP + SSE server running alongside gRPC on port 8080.

Provides REST endpoints for session/video CRUD and SSE streams for
agent chat responses and analysis progress — consumed by the Electron
frontend whose WebView can't make raw TCP gRPC calls.

SSE event format:
  data: <JSON>\n\n

All agent events are serialised as {"type": "<event_type>", ...fields}.
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator

import structlog
from aiohttp import web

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

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.connection import Database

log = structlog.get_logger(__name__)

_CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


# ── SSE helpers ───────────────────────────────────────────────────────────────

def _event_to_dict(event: Any) -> dict:
    if isinstance(event, ThinkingEvent):
        return {"type": "thinking", "agent": event.agent.value,
                "thought": event.thought, "confidence": event.confidence}
    if isinstance(event, ChunkEvent):
        return {"type": "chunk", "chunk": event.chunk}
    if isinstance(event, ToolCallStartEvent):
        return {"type": "tool_start", "tool": event.tool_name, "server": event.mcp_server}
    if isinstance(event, ToolCallCompleteEvent):
        return {"type": "tool_done", "tool": event.tool_name,
                "server": event.mcp_server, "summary": event.result_summary}
    if isinstance(event, ToolCallFailedEvent):
        return {"type": "tool_fail", "tool": event.tool_name, "error": event.error}
    if isinstance(event, ClarificationEvent):
        return {"type": "clarification", "clarification_id": event.clarification_id,
                "question": event.question, "options": event.options,
                "confidence": event.confidence}
    if isinstance(event, CompleteEvent):
        return {"type": "complete", "content": event.full_content,
                "confidence": event.confidence, "agent": event.agent_kind.value,
                "tools": event.tools_called, "files": event.generated_files}
    if isinstance(event, ErrorEvent):
        return {"type": "error", "message": event.message, "code": event.code}
    return {"type": "unknown"}


async def _sse_stream(
    response: web.StreamResponse,
    event_gen: AsyncIterator[Any],
) -> None:
    async for event in event_gen:
        data = json.dumps(_event_to_dict(event))
        await response.write(f"data: {data}\n\n".encode())


async def _sse_response(request: web.Request) -> web.StreamResponse:
    resp = web.StreamResponse(
        status=200,
        headers={
            **_CORS_HEADERS,
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
    await resp.prepare(request)
    return resp


# ── App factory ───────────────────────────────────────────────────────────────

@web.middleware
async def _cors_middleware(request: web.Request, handler):
    """Inject CORS headers on every response including errors."""
    if request.method == "OPTIONS":
        return web.Response(headers=_CORS_HEADERS)
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        exc.headers.update(_CORS_HEADERS)
        raise
    for k, v in _CORS_HEADERS.items():
        response.headers[k] = v
    return response


def create_app(settings: "Settings", db: "Database") -> web.Application:
    app = web.Application(middlewares=[_cors_middleware])

    # Inject dependencies into app state
    app["settings"] = settings
    app["db"] = db

    app.router.add_routes(_build_routes())

    return app


def _build_routes() -> list[web.RouteDef]:
    return [
        # Sessions
        web.post("/api/sessions",             _create_session),
        web.get("/api/sessions",              _list_sessions),
        web.get("/api/sessions/{sid}",        _get_session),
        web.patch("/api/sessions/{sid}",      _update_session),
        web.delete("/api/sessions/{sid}",     _delete_session),
        web.get("/api/sessions/{sid}/messages", _get_history),

        # Chat (SSE)
        web.post("/api/sessions/{sid}/messages",      _send_message),
        web.post("/api/sessions/{sid}/clarifications", _respond_clarification),

        # Videos
        web.post("/api/videos/register",     _register_video),
        web.post("/api/videos/upload",       _upload_video),
        web.get("/api/videos",               _list_videos),
        web.get("/api/videos/{vid}",         _get_video),
        web.delete("/api/videos/{vid}",      _delete_video),
        web.post("/api/videos/{vid}/analysis", _start_analysis),
        web.get("/api/videos/{vid}/analysis/{aid}/progress", _watch_progress),
        web.get("/api/videos/{vid}/results", _get_analysis_results),
        web.get("/api/videos/{vid}/frames/{name}", _serve_frame),

        # Reports
        web.get("/api/sessions/{sid}/reports", _list_reports),
        web.get("/api/videos/{vid}/reports",   _list_video_reports),
        web.get("/api/files/{fid}",            _download_file),

        # Health
        web.get("/health", lambda r: _json({"status": "ok"})),
    ]


# ── Dependency helpers ────────────────────────────────────────────────────────

def _repos(request: web.Request):
    db = request.app["db"]
    from src.database.repositories import (
        MessageRepository, SessionRepository, VideoRepository,
    )
    from src.database.repositories.report_repo import ReportRepository
    return (
        SessionRepository(db),
        MessageRepository(db),
        VideoRepository(db),
        ReportRepository(db),
    )


def _orchestrator(request: web.Request):
    if "orchestrator" not in request.app:
        from src.agents.orchestrator import Orchestrator
        from src.database.repositories.video_repo import VideoRepository
        from src.mcp_servers.registry import get_registry
        settings = request.app["settings"]
        db = request.app["db"]
        videos = VideoRepository(db)
        request.app["orchestrator"] = Orchestrator(get_registry(), settings, videos)
    return request.app["orchestrator"]


def _json(data: Any, status: int = 200) -> web.Response:
    return web.Response(
        status=status,
        body=json.dumps(data, default=str).encode(),
        content_type="application/json",
        headers=_CORS_HEADERS,
    )


def _err(msg: str, status: int = 400) -> web.Response:
    return _json({"error": msg}, status)


# ── Session handlers ──────────────────────────────────────────────────────────

async def _create_session(request: web.Request) -> web.Response:
    body = await request.json()
    sessions, *_ = _repos(request)
    session = await sessions.create(
        id=str(uuid.uuid4()),
        title=body.get("title", "New Session"),
        video_id=body.get("video_id") or None,
    )
    return _json(_session_dict(session), 201)


async def _list_sessions(request: web.Request) -> web.Response:
    page = int(request.rel_url.query.get("page", 1))
    size = int(request.rel_url.query.get("page_size", 20))
    sessions, *_ = _repos(request)
    records, total = await sessions.list(page=page, page_size=size)
    return _json({"sessions": [_session_dict(r) for r in records], "total": total})


async def _get_session(request: web.Request) -> web.Response:
    sessions, *_ = _repos(request)
    try:
        s = await sessions.get(request.match_info["sid"])
        return _json(_session_dict(s))
    except Exception:
        return _err("Session not found", 404)


async def _update_session(request: web.Request) -> web.Response:
    body = await request.json()
    sessions, *_ = _repos(request)
    s = await sessions.update_title(request.match_info["sid"], body.get("title", ""))
    return _json(_session_dict(s))


async def _delete_session(request: web.Request) -> web.Response:
    sessions, *_ = _repos(request)
    ok = await sessions.delete(request.match_info["sid"])
    return _json({"success": ok})


async def _get_history(request: web.Request) -> web.Response:
    _, messages, *_ = _repos(request)
    page = int(request.rel_url.query.get("page", 1))
    size = int(request.rel_url.query.get("page_size", 50))
    records, total = await messages.list_for_session(
        request.match_info["sid"], page=page, page_size=size
    )
    return _json({"messages": [_msg_dict(m) for m in records], "total": total})


# ── Chat SSE handlers ─────────────────────────────────────────────────────────

async def _send_message(request: web.Request) -> web.StreamResponse:
    body = await request.json()
    sid = request.match_info["sid"]
    content = body.get("content", "")
    video_id: str | None = body.get("video_id") or None

    sessions, messages, *_ = _repos(request)

    try:
        session = await sessions.get(sid)
    except Exception:
        return _err("Session not found", 404)

    if not video_id:
        video_id = session.video_id or None

    from src.database.repositories import CreateMessageParams
    await messages.create(
        CreateMessageParams(
            id=str(uuid.uuid4()), session_id=sid, role="user", content=content,
        )
    )
    await sessions.touch(sid)

    orch = _orchestrator(request)
    resp = await _sse_response(request)

    full_content = ""
    tools_called: list[str] = []
    confidence = 0.0
    agent_kind = AgentKind.ORCHESTRATOR
    is_clarif = False

    generated_files: list[dict] = []

    async for event in orch.handle_message(content, video_id):
        data = json.dumps(_event_to_dict(event))
        await resp.write(f"data: {data}\n\n".encode())

        if isinstance(event, ChunkEvent):
            full_content += event.chunk
        elif isinstance(event, CompleteEvent):
            full_content = event.full_content
            confidence = event.confidence
            agent_kind = event.agent_kind
            tools_called = event.tools_called
            generated_files = event.generated_files or []
        elif isinstance(event, ClarificationEvent):
            is_clarif = True
            full_content = event.question

    asst_id = str(uuid.uuid4())
    await messages.create(
        CreateMessageParams(
            id=asst_id, session_id=sid, role="assistant",
            content=full_content, tools_called=tools_called,
            confidence=confidence, was_clarification=is_clarif,
        )
    )
    await sessions.touch(sid)

    # Persist any generated report files to the DB
    if generated_files:
        from pathlib import Path as _Path
        from src.database.repositories.report_repo import ReportRepository
        reports_repo = ReportRepository(request.app["db"])
        for gf in generated_files:
            fpath = _Path(gf.get("path", ""))
            if fpath.exists():
                try:
                    await reports_repo.create(
                        id=str(uuid.uuid4()),
                        session_id=sid,
                        video_id=video_id,
                        file_type=gf.get("type", "unknown"),
                        filename=fpath.name,
                        absolute_path=str(fpath),
                        file_size_bytes=fpath.stat().st_size,
                        title=f"Report — {fpath.stem}",
                    )
                except Exception as exc:
                    log.warning("report_save_failed", path=str(fpath), error=str(exc))

    done = json.dumps({"type": "done", "message_id": asst_id})
    await resp.write(f"data: {done}\n\n".encode())
    return resp


async def _respond_clarification(request: web.Request) -> web.StreamResponse:
    body = await request.json()
    sid = request.match_info["sid"]
    sessions, messages, *_ = _repos(request)

    try:
        session = await sessions.get(sid)
    except Exception:
        return _err("Session not found", 404)

    orch = _orchestrator(request)
    resp = await _sse_response(request)

    full_content = ""
    tools_called: list[str] = []
    confidence = 0.0
    agent_kind = AgentKind.ORCHESTRATOR

    async for event in orch.handle_clarification(
        clarification_id=body.get("clarification_id", ""),
        chosen_option=body.get("chosen_option", ""),
        free_text=body.get("free_text", ""),
        video_id=session.video_id or None,
    ):
        data = json.dumps(_event_to_dict(event))
        await resp.write(f"data: {data}\n\n".encode())

        if isinstance(event, ChunkEvent):
            full_content += event.chunk
        elif isinstance(event, CompleteEvent):
            full_content = event.full_content
            confidence = event.confidence
            agent_kind = event.agent_kind
            tools_called = event.tools_called

    from src.database.repositories import CreateMessageParams
    msg_id = str(uuid.uuid4())
    await messages.create(
        CreateMessageParams(
            id=msg_id, session_id=sid, role="assistant",
            content=full_content, tools_called=tools_called,
            confidence=confidence, was_clarification=True,
        )
    )
    await sessions.touch(sid)

    done = json.dumps({"type": "done", "message_id": msg_id})
    await resp.write(f"data: {done}\n\n".encode())
    return resp


# ── Video handlers ────────────────────────────────────────────────────────────

async def _register_video(request: web.Request) -> web.Response:
    """Register a video by local file path (no binary upload needed — same machine)."""
    body = await request.json()
    file_path = Path(body.get("file_path", ""))
    settings = request.app["settings"]

    if not file_path.exists():
        return _err(f"File not found: {file_path}", 400)

    video_id = str(uuid.uuid4())
    dest = settings.upload_dir / video_id / file_path.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(file_path), str(dest))

    _, _, videos, _ = _repos(request)
    record = await videos.create(
        id=video_id,
        filename=file_path.name,
        absolute_path=str(dest),
        file_size_bytes=dest.stat().st_size,
        mime_type=body.get("mime_type", "video/mp4"),
    )
    return _json(_video_dict(record), 201)


async def _upload_video(request: web.Request) -> web.Response:
    """Accept a multipart file upload from the browser (browser mode can't send local paths)."""
    settings = request.app["settings"]
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        return _err("Expected multipart field 'file'", 400)

    filename = field.filename or "video.mp4"
    video_id = str(uuid.uuid4())
    dest = settings.upload_dir / video_id / filename
    dest.parent.mkdir(parents=True, exist_ok=True)

    size = 0
    with dest.open("wb") as f:
        while True:
            chunk = await field.read_chunk(65536)
            if not chunk:
                break
            f.write(chunk)
            size += len(chunk)

    mime = field.headers.get("Content-Type", "video/mp4")
    _, _, videos, _ = _repos(request)
    record = await videos.create(
        id=video_id,
        filename=filename,
        absolute_path=str(dest),
        file_size_bytes=size,
        mime_type=mime,
    )
    return _json(_video_dict(record), 201)


async def _list_videos(request: web.Request) -> web.Response:
    _, _, videos, _ = _repos(request)
    page = int(request.rel_url.query.get("page", 1))
    size = int(request.rel_url.query.get("page_size", 20))
    records, total = await videos.list(page=page, page_size=size)
    return _json({"videos": [_video_dict(r) for r in records], "total": total})


async def _get_video(request: web.Request) -> web.Response:
    _, _, videos, _ = _repos(request)
    try:
        v = await videos.get(request.match_info["vid"])
        return _json(_video_dict(v))
    except Exception:
        return _err("Video not found", 404)


async def _delete_video(request: web.Request) -> web.Response:
    _, _, videos, _ = _repos(request)
    vid = request.match_info["vid"]

    # Fetch record before deletion so we have file paths.
    try:
        record = await videos.get(vid)
    except Exception:
        return _err("Video not found", 404)

    ok = await videos.delete(vid)
    if not ok:
        return _json({"success": False})

    # Remove uploaded video file.
    try:
        uploaded = Path(record.absolute_path)
        if uploaded.exists():
            uploaded.unlink()
    except Exception as exc:
        log.warning("delete_video_file_failed", path=record.absolute_path, error=str(exc))

    # Remove extracted frames / audio directory.
    settings: "Settings" = request.app["settings"]
    work_dir = settings.output_dir / vid
    try:
        if work_dir.exists():
            shutil.rmtree(work_dir)
    except Exception as exc:
        log.warning("delete_video_workdir_failed", path=str(work_dir), error=str(exc))

    return _json({"success": True})


async def _start_analysis(request: web.Request) -> web.Response:
    import asyncio
    from src.agents.analysis_pipeline import run_pipeline
    from src.mcp_servers.registry import get_registry

    vid = request.match_info["vid"]
    body = await request.json()
    _, _, videos, _ = _repos(request)
    settings = request.app["settings"]

    try:
        video = await videos.get(vid)
    except Exception:
        return _err("Video not found", 404)

    if video.analysis_status == "completed" and not body.get("force_rerun", False):
        return _json({"analysis_id": f"cached-{vid}", "was_cached": True})

    analysis_id = str(uuid.uuid4())
    await videos.update_status(vid, status="pending")

    asyncio.create_task(
        run_pipeline(
            analysis_id=analysis_id,
            video_id=vid,
            video_path=video.absolute_path,
            registry=get_registry(),
            settings=settings,
            videos=videos,
        )
    )
    return _json({"analysis_id": analysis_id, "was_cached": False}, 202)


async def _watch_progress(request: web.Request) -> web.StreamResponse:
    import asyncio
    from src.agents.analysis_pipeline import get_progress

    aid = request.match_info["aid"]
    vid = request.match_info["vid"]
    resp = await _sse_response(request)

    for _ in range(600):
        progress = get_progress(aid)
        if progress:
            data = json.dumps({
                "stage": progress.stage,
                "progress": progress.progress,
                "message": progress.message,
                "status": progress.status,
            })
            await resp.write(f"data: {data}\n\n".encode())
            if progress.status in ("completed", "failed"):
                break
        else:
            _, _, videos, _ = _repos(request)
            try:
                video = await videos.get(vid)
                data = json.dumps({
                    "stage": "queued", "progress": 0.0,
                    "message": "Waiting for pipeline…",
                    "status": video.analysis_status,
                })
                await resp.write(f"data: {data}\n\n".encode())
            except Exception:
                pass
        await asyncio.sleep(1.0)
    return resp


# ── Analysis result handlers ──────────────────────────────────────────────────

async def _get_analysis_results(request: web.Request) -> web.Response:
    _, _, videos, _ = _repos(request)
    vid = request.match_info["vid"]
    try:
        results = await videos.get_all_analysis_results(vid)
        return _json({"video_id": vid, "results": results})
    except Exception as exc:
        return _err(str(exc), 404)


# ── Report handlers ───────────────────────────────────────────────────────────

async def _list_reports(request: web.Request) -> web.Response:
    _, _, _, reports = _repos(request)
    records, _ = await reports.list(session_id=request.match_info["sid"])
    return _json({"reports": [_report_dict(r) for r in records]})


async def _list_video_reports(request: web.Request) -> web.Response:
    _, _, _, reports = _repos(request)
    records, _ = await reports.list(video_id=request.match_info["vid"])
    return _json({"reports": [_report_dict(r) for r in records]})


async def _serve_frame(request: web.Request) -> web.Response:
    """Serve a saved keyframe JPEG for the Insights panel detail view."""
    from aiohttp.web_fileresponse import FileResponse

    settings: "Settings" = request.app["settings"]
    vid = request.match_info["vid"]
    name = request.match_info["name"]

    # Path-traversal guard: only a bare filename is allowed.
    if "/" in name or "\\" in name or ".." in name or not name.endswith((".jpg", ".jpeg", ".png")):
        return _err("Invalid frame name", 400)

    fpath = (settings.output_dir / vid / "frames" / name).resolve()
    frames_dir = (settings.output_dir / vid / "frames").resolve()
    if frames_dir not in fpath.parents or not fpath.exists():
        return _err("Frame not found", 404)

    mime = "image/png" if name.endswith(".png") else "image/jpeg"
    return FileResponse(
        fpath,
        headers={
            **_CORS_HEADERS,
            "Content-Type": mime,
            "Cache-Control": "public, max-age=86400",
        },
    )


async def _download_file(request: web.Request) -> web.Response:
    import mimetypes
    from pathlib import Path as _Path
    from aiohttp.web_fileresponse import FileResponse
    _, _, _, reports = _repos(request)
    fid = request.match_info["fid"]
    try:
        record = await reports.get(fid)
    except Exception:
        return _err("File not found", 404)
    fpath = _Path(record.absolute_path)
    if not fpath.exists():
        return _err("File not found on disk", 404)
    mime, _ = mimetypes.guess_type(str(fpath))
    return FileResponse(
        fpath,
        headers={
            **_CORS_HEADERS,
            "Content-Disposition": f'attachment; filename="{fpath.name}"',
            "Content-Type": mime or "application/octet-stream",
        },
    )


# ── Serialisers ───────────────────────────────────────────────────────────────

def _session_dict(r: Any) -> dict:
    return {
        "id": r.id, "title": r.title,
        "video_id": r.video_id or None,
        "message_count": r.message_count,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }


def _msg_dict(r: Any) -> dict:
    return {
        "id": r.id, "session_id": r.session_id,
        "role": r.role, "content": r.content,
        "tools_called": r.tools_called,
        "confidence": r.confidence,
        "was_clarification": r.was_clarification,
        "created_at": r.created_at,
    }


def _video_dict(r: Any) -> dict:
    return {
        "id": r.id, "filename": r.filename,
        "absolute_path": r.absolute_path,
        "file_size_bytes": r.file_size_bytes,
        "duration_seconds": r.duration_seconds,
        "width": r.width, "height": r.height,
        "fps": r.fps, "codec": r.codec,
        "mime_type": r.mime_type,
        "analysis_status": r.analysis_status,
        "uploaded_at": r.uploaded_at,
        "analyzed_at": r.analyzed_at,
    }


def _report_dict(r: Any) -> dict:
    return {
        "id": r.id, "session_id": r.session_id,
        "video_id": r.video_id, "file_type": r.file_type,
        "filename": r.filename, "title": r.title,
        "absolute_path": r.absolute_path,
        "file_size_bytes": r.file_size_bytes,
        "created_at": r.created_at,
    }


# ── Runner ────────────────────────────────────────────────────────────────────

async def run_http_server(settings: "Settings", db: "Database") -> None:
    """Start the aiohttp HTTP server on port 8080 (runs forever)."""
    app = create_app(settings, db)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 8080)
    await site.start()
    log.info("http_server_started", address="http://127.0.0.1:8080")

"""MCPRegistry — agent-facing client wrapper for all MCP servers.

Each MCP server runs as a separate Python subprocess (PythonStdioTransport).
The registry owns the transport configuration and exposes a single
``call(server, tool, args)`` helper so agents don't deal with transport
lifecycle directly.

Usage (inside an agent coroutine):
    registry = MCPRegistry()
    result = await registry.call("video_processing", "probe_video", {"video_path": "..."})
    result = await registry.call("transcription", "transcribe_video", {...})
    result = await registry.call("vision", "detect_objects", {...})
    result = await registry.call("report", "generate_pdf", {...})
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# Absolute path to backend root (this file is at backend/src/mcp_servers/registry.py)
_BACKEND_ROOT = Path(__file__).parent.parent.parent

_SERVERS: dict[str, Path] = {
    "video_processing": _BACKEND_ROOT / "src" / "mcp_servers" / "video_processing" / "server.py",
    "transcription":    _BACKEND_ROOT / "src" / "mcp_servers" / "transcription" / "server.py",
    "vision":           _BACKEND_ROOT / "src" / "mcp_servers" / "vision" / "server.py",
    "report":           _BACKEND_ROOT / "src" / "mcp_servers" / "report" / "server.py",
}


class MCPRegistry:
    """Spawn and call MCP server tools via FastMCP stdio transports.

    The registry is *stateless* across calls — each ``call()`` opens a fresh
    stdio subprocess, executes the tool, and closes the process. This keeps
    things simple and avoids zombie processes, at the cost of one subprocess
    startup per tool call (~100-200 ms overhead). For hot paths (e.g. a
    frame loop), callers should batch work into a single tool call.
    """

    def __init__(self, python_cmd: str | None = None) -> None:
        # Use the same Python interpreter that launched the backend so all
        # venv packages (fastmcp, cv2, etc.) are available in subprocesses.
        self._python = python_cmd or sys.executable

    async def call(
        self,
        server: str,
        tool: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout: float = 120.0,
    ) -> Any:
        """Call *tool* on *server* with *arguments* and return the result data.

        Args:
            server: One of "video_processing", "transcription", "vision", "report".
            tool: Name of the MCP tool to invoke.
            arguments: Tool input dict (must match the tool's parameter schema).
            timeout: Subprocess timeout in seconds.

        Returns:
            The ``data`` field of the CallToolResult — i.e. the tool's
            return value, already parsed from JSON.

        Raises:
            KeyError: If *server* name is unknown.
            RuntimeError: If the MCP tool returns an error or the subprocess
                fails to start.
        """
        if server not in _SERVERS:
            raise KeyError(f"Unknown MCP server '{server}'. Available: {list(_SERVERS)}")

        # Transcription runs in-process, not via an MCP stdio subprocess: the
        # faster-whisper/ctranslate2 native backend deadlocks when its thread
        # pool initialises inside the subprocess (FastMCP intercepts the pipe and
        # the C++ stream init never completes). In-process it runs in ~0.5s.
        if server == "transcription":
            from src.mcp_servers.transcription.inproc import dispatch
            log.debug("mcp_call_inproc", server=server, tool=tool)
            result = await dispatch(tool, arguments or {})
            log.debug("mcp_call_inproc_ok", server=server, tool=tool)
            return result

        if server == "vision":
            from src.mcp_servers.vision.inproc import dispatch as vision_dispatch
            log.debug("mcp_call_inproc", server=server, tool=tool)
            result = await vision_dispatch(tool, arguments or {})
            log.debug("mcp_call_inproc_ok", server=server, tool=tool)
            return result

        script_path = _SERVERS[server]
        if not script_path.exists():
            raise FileNotFoundError(f"MCP server script not found: {script_path}")

        from fastmcp import Client
        from fastmcp.client.transports import PythonStdioTransport

        transport = PythonStdioTransport(
            script_path=script_path,
            python_cmd=self._python,
            cwd=str(_BACKEND_ROOT),
        )

        log.debug("mcp_call", server=server, tool=tool)

        async with Client(transport, timeout=timeout) as client:
            result = await client.call_tool(tool, arguments or {})

        if result.is_error:
            raise RuntimeError(
                f"MCP tool error — server={server} tool={tool}: {result.data}"
            )

        log.debug("mcp_call_ok", server=server, tool=tool)
        return result.data

    # ── Convenience wrappers ──────────────────────────────────────────────────

    async def probe_video(self, video_path: str) -> dict:
        return await self.call("video_processing", "probe_video", {"video_path": video_path})

    async def extract_audio(self, video_path: str, output_path: str, sample_rate: int = 16000) -> dict:
        return await self.call(
            "video_processing", "extract_audio",
            {"video_path": video_path, "output_path": output_path, "sample_rate": sample_rate},
        )

    async def extract_frames(
        self, video_path: str, output_dir: str, max_frames: int = 30
    ) -> dict:
        return await self.call(
            "video_processing", "extract_frames",
            {"video_path": video_path, "output_dir": output_dir, "max_frames": max_frames},
        )

    async def sample_keyframes(
        self, video_path: str, output_dir: str, n_frames: int = 8
    ) -> dict:
        return await self.call(
            "video_processing", "sample_keyframes",
            {"video_path": video_path, "output_dir": output_dir, "n_frames": n_frames},
        )

    async def transcribe(
        self, audio_path: str, model_size: str = "base", language: str | None = None
    ) -> dict:
        args: dict[str, Any] = {"audio_path": audio_path, "model_size": model_size}
        if language:
            args["language"] = language
        return await self.call("transcription", "transcribe_video", args, timeout=300.0)

    async def summarize(self, text: str, n_sentences: int = 5) -> dict:
        return await self.call(
            "transcription", "summarize_transcript",
            {"text": text, "n_sentences": n_sentences},
        )

    async def detect_objects(self, image_path: str, confidence: float = 0.3) -> dict:
        return await self.call(
            "vision", "detect_objects",
            {"image_path": image_path, "confidence_threshold": confidence},
            timeout=60.0,
        )

    async def caption_frame(self, image_path: str) -> dict:
        return await self.call(
            "vision", "generate_captions",
            {"image_path": image_path},
            timeout=120.0,
        )

    async def ocr_frame(self, image_path: str, min_confidence: float = 0.4) -> dict:
        return await self.call(
            "vision", "extract_text_ocr",
            {"image_path": image_path, "min_confidence": min_confidence},
            timeout=60.0,
        )

    async def detect_graphs(self, image_path: str) -> dict:
        return await self.call(
            "vision", "detect_graphs",
            {"image_path": image_path},
        )

    async def generate_pdf(self, report_data: dict, output_path: str) -> dict:
        return await self.call(
            "report", "generate_pdf",
            {"report_data": report_data, "output_path": output_path},
            timeout=60.0,
        )

    async def generate_pptx(self, report_data: dict, output_path: str) -> dict:
        return await self.call(
            "report", "generate_pptx",
            {"report_data": report_data, "output_path": output_path},
            timeout=60.0,
        )


_registry: MCPRegistry | None = None


def get_registry(python_cmd: str | None = None) -> MCPRegistry:
    global _registry
    if _registry is None:
        _registry = MCPRegistry(python_cmd)
    return _registry

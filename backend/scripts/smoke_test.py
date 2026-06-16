"""Quick smoke test against a running backend.

Usage (with backend already running in another terminal):
    python scripts/smoke_test.py

What it tests:
  1. ChatService.ListSessions     → empty list (server responds)
  2. ChatService.CreateSession    → new session returned
  3. ChatService.SendMessage      → streaming response received
  4. ChatService.GetChatHistory   → message history persisted
  5. VideoService.ListVideos      → empty list
  6. ReportService.ListReports    → empty list
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure repo root is on path so `generated` package resolves.
_BACKEND = Path(__file__).parent.parent
sys.path.insert(0, str(_BACKEND))

# Auto-generate stubs if needed (same logic as main.py).
from main import ensure_grpc_stubs
ensure_grpc_stubs()

import grpc
from generated import (
    chat_service_pb2,
    chat_service_pb2_grpc,
    common_pb2,
    report_service_pb2,
    report_service_pb2_grpc,
    video_service_pb2,
    video_service_pb2_grpc,
)

TARGET = "localhost:50051"
PASS = "✓"
FAIL = "✗"


def run() -> None:
    with grpc.insecure_channel(TARGET) as channel:
        chat   = chat_service_pb2_grpc.ChatServiceStub(channel)
        videos = video_service_pb2_grpc.VideoServiceStub(channel)
        reports = report_service_pb2_grpc.ReportServiceStub(channel)

        results: list[tuple[str, bool, str]] = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            icon = PASS if ok else FAIL
            print(f"  {icon}  {name}" + (f"  — {detail}" if detail else ""))
            results.append((name, ok, detail))

        print(f"\n{'─'*55}")
        print(f"  Smoke test → {TARGET}")
        print(f"{'─'*55}\n")

        # 1. List sessions (empty)
        try:
            resp = chat.ListSessions(
                chat_service_pb2.ListSessionsRequest(
                    pagination=common_pb2.PaginationRequest(page=1, page_size=10)
                )
            )
            check("ChatService.ListSessions", True, f"{resp.pagination.total_items} sessions")
        except grpc.RpcError as e:
            check("ChatService.ListSessions", False, e.details())

        # 2. Create session
        session_id = ""
        try:
            resp = chat.CreateSession(
                chat_service_pb2.CreateSessionRequest(title="Smoke Test Session")
            )
            session_id = resp.session.id
            check("ChatService.CreateSession", bool(session_id), f"id={session_id[:8]}…")
        except grpc.RpcError as e:
            check("ChatService.CreateSession", False, e.details())

        # 3. SendMessage (streaming)
        if session_id:
            try:
                chunks = []
                stream = chat.SendMessage(
                    chat_service_pb2.SendMessageRequest(
                        session_id=session_id,
                        content="Hello, are you there?",
                    )
                )
                complete_evt = None
                for event in stream:
                    which = event.WhichOneof("event")
                    if which == "chunk":
                        chunks.append(event.chunk.chunk)
                    elif which == "complete":
                        complete_evt = event.complete
                full = "".join(chunks)
                check(
                    "ChatService.SendMessage",
                    bool(full) and complete_evt is not None,
                    f"{len(chunks)} chunks, msg_id={complete_evt.message_id[:8] if complete_evt else '?'}…",
                )
            except grpc.RpcError as e:
                check("ChatService.SendMessage", False, e.details())

        # 4. GetChatHistory
        if session_id:
            try:
                resp = chat.GetChatHistory(
                    chat_service_pb2.GetChatHistoryRequest(
                        session_id=session_id,
                        pagination=common_pb2.PaginationRequest(page=1, page_size=50),
                    )
                )
                check(
                    "ChatService.GetChatHistory",
                    resp.pagination.total_items == 2,
                    f"{resp.pagination.total_items} messages (user + assistant)",
                )
            except grpc.RpcError as e:
                check("ChatService.GetChatHistory", False, e.details())

        # 5. List videos
        try:
            resp = videos.ListVideos(
                video_service_pb2.ListVideosRequest(
                    pagination=common_pb2.PaginationRequest(page=1, page_size=10)
                )
            )
            check("VideoService.ListVideos", True, f"{resp.pagination.total_items} videos")
        except grpc.RpcError as e:
            check("VideoService.ListVideos", False, e.details())

        # 6. List reports
        try:
            resp = reports.ListReports(
                report_service_pb2.ListReportsRequest(
                    pagination=common_pb2.PaginationRequest(page=1, page_size=10)
                )
            )
            check("ReportService.ListReports", True, f"{resp.pagination.total_items} reports")
        except grpc.RpcError as e:
            check("ReportService.ListReports", False, e.details())

        # Summary
        passed = sum(1 for _, ok, _ in results if ok)
        total  = len(results)
        print(f"\n{'─'*55}")
        print(f"  Result: {passed}/{total} passed")
        print(f"{'─'*55}\n")
        sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    run()

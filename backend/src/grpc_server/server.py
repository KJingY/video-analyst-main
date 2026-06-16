from __future__ import annotations

import asyncio
import signal
from typing import TYPE_CHECKING

import grpc
import grpc.aio
import structlog
from grpc_reflection.v1alpha import reflection

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.connection import Database

log = structlog.get_logger(__name__)

# Maximum message sizes for large video chunk uploads.
_GRPC_OPTIONS = [
    ("grpc.max_receive_message_length", 128 * 1024 * 1024),  # 128 MB
    ("grpc.max_send_message_length",    128 * 1024 * 1024),
    ("grpc.keepalive_time_ms", 30_000),
    ("grpc.keepalive_timeout_ms", 10_000),
]


async def run_server(settings: "Settings", db: "Database") -> None:
    """Start the gRPC server and block until a shutdown signal is received."""

    # Deferred import: handlers import from generated stubs which are
    # created by main.py before this function is called.
    from generated import (  # type: ignore[import]
        chat_service_pb2,
        chat_service_pb2_grpc,
        report_service_pb2,
        report_service_pb2_grpc,
        video_service_pb2,
        video_service_pb2_grpc,
    )
    from .handlers.chat_handler import ChatServiceHandler
    from .handlers.report_handler import ReportServiceHandler
    from .handlers.video_handler import VideoServiceHandler
    from .interceptors import ErrorHandlingInterceptor, LoggingInterceptor

    server = grpc.aio.server(
        interceptors=[LoggingInterceptor(), ErrorHandlingInterceptor()],
        options=_GRPC_OPTIONS,
    )

    # Register service handlers.
    chat_handler = ChatServiceHandler(db, settings)
    chat_service_pb2_grpc.add_ChatServiceServicer_to_server(chat_handler, server)

    video_handler = VideoServiceHandler(db, settings)
    video_service_pb2_grpc.add_VideoServiceServicer_to_server(video_handler, server)

    report_handler = ReportServiceHandler(db, settings)
    report_service_pb2_grpc.add_ReportServiceServicer_to_server(report_handler, server)

    # Enable server reflection so grpcurl works out of the box.
    service_names = (
        chat_service_pb2.DESCRIPTOR.services_by_name["ChatService"].full_name,
        video_service_pb2.DESCRIPTOR.services_by_name["VideoService"].full_name,
        report_service_pb2.DESCRIPTOR.services_by_name["ReportService"].full_name,
        reflection.SERVICE_NAME,
    )
    reflection.enable_server_reflection(service_names, server)

    listen_addr = settings.grpc_address
    server.add_insecure_port(listen_addr)

    await server.start()
    log.info("grpc_server_started", address=listen_addr)

    # Graceful shutdown on SIGINT / SIGTERM (SIGTERM is Ctrl+C on Windows too).
    shutdown_event = asyncio.Event()

    def _on_signal() -> None:
        log.info("shutdown_signal_received")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _on_signal)
        except NotImplementedError:
            # Windows does not support add_signal_handler for all signals.
            pass

    await shutdown_event.wait()
    log.info("grpc_server_stopping")
    await server.stop(grace=5)
    log.info("grpc_server_stopped")

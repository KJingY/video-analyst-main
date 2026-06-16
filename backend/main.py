"""Video Analyst Backend — entry point.

Startup sequence:
  1. Load configuration from .env
  2. Configure structured logging
  3. Generate gRPC protobuf stubs (first run only, via grpcio-tools Python API)
  4. Connect to SQLite and run pending migrations
  5. Start gRPC server on 127.0.0.1:50051
  6. Block until SIGINT / SIGTERM
  7. Gracefully disconnect database

Usage:
  python main.py                    # start server
  python main.py --regen-stubs      # force-regenerate protobuf stubs and exit
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

# Project root on sys.path so `src.*` and `generated.*` resolve.
_ROOT = Path(__file__).parent
sys.path.insert(0, str(_ROOT))

_PROTO_DIR = _ROOT.parent / "shared" / "proto"
_GEN_DIR = _ROOT / "generated"
_STUB_MARKER = _GEN_DIR / "chat_service_pb2.py"


def ensure_grpc_stubs(*, force: bool = False) -> None:
    """Generate Python gRPC stubs from .proto files.

    Uses the grpcio-tools Python API directly — no external `protoc` binary
    required. Skips generation if stubs already exist unless `force=True`.
    """
    if not force and _STUB_MARKER.exists():
        return

    try:
        from grpc_tools import protoc
        import grpc_tools
    except ImportError as e:
        raise RuntimeError(
            "grpcio-tools is not installed. "
            "Run: pip install grpcio-tools"
        ) from e

    if not _PROTO_DIR.exists():
        raise FileNotFoundError(
            f"Proto directory not found: {_PROTO_DIR}\n"
            "Ensure you are running from the backend/ directory inside the repo."
        )

    well_known = Path(grpc_tools.__file__).parent / "_proto"
    _GEN_DIR.mkdir(parents=True, exist_ok=True)

    proto_files = sorted(_PROTO_DIR.glob("*.proto"))
    if not proto_files:
        raise FileNotFoundError(f"No .proto files found in {_PROTO_DIR}")

    print(f"Generating gRPC stubs from {_PROTO_DIR} -> {_GEN_DIR}")
    for proto_file in proto_files:
        argv = [
            "grpc_tools.protoc",
            f"--proto_path={_PROTO_DIR}",
            f"--proto_path={well_known}",
            f"--python_out={_GEN_DIR}",
            f"--grpc_python_out={_GEN_DIR}",
            f"--pyi_out={_GEN_DIR}",
            str(proto_file),
        ]
        result = protoc.main(argv)
        if result != 0:
            raise RuntimeError(f"protoc failed for {proto_file.name} (exit {result})")
        print(f"  ✓ {proto_file.name}")

    # grpcio-tools generates absolute imports like `import chat_service_pb2`.
    # Fix ALL generated files (both *_pb2.py and *_pb2_grpc.py) to use
    # relative imports so the generated/ package works correctly.
    for gen_file in _GEN_DIR.glob("*_pb2*.py"):
        text = gen_file.read_text(encoding="utf-8")
        fixed = re.sub(r"^import (\w+_pb2)", r"from . import \1", text, flags=re.MULTILINE)
        gen_file.write_text(fixed, encoding="utf-8")

    # Ensure __init__.py marker exists after generation.
    init_path = _GEN_DIR / "__init__.py"
    if not init_path.exists():
        init_path.write_text("# Auto-generated package\n", encoding="utf-8")

    print("gRPC stubs generated successfully.\n")


async def _main() -> None:
    from src.core.config import get_settings
    from src.core.logger import configure_logging
    from src.database.connection import Database
    from src.grpc_server.server import run_server
    from src.http_server.server import run_http_server

    settings = get_settings()
    configure_logging(settings)

    import structlog
    log = structlog.get_logger(__name__)

    log.info("backend_starting", grpc_address=settings.grpc_address, http_address="http://127.0.0.1:8080")

    db = Database(settings.db_path)
    try:
        await db.connect()
        # Start HTTP server as a background task; gRPC server blocks until shutdown.
        http_task = asyncio.create_task(run_http_server(settings, db))
        await run_server(settings, db)
        http_task.cancel()
    finally:
        await db.disconnect()
        log.info("backend_stopped")


def main() -> None:
    if "--regen-stubs" in sys.argv:
        ensure_grpc_stubs(force=True)
        print("Done. Start the server with: python main.py")
        return

    ensure_grpc_stubs()
    asyncio.run(_main())


if __name__ == "__main__":
    main()

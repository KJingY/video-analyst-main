from __future__ import annotations

from enum import Enum

import grpc


class ErrorCode(str, Enum):
    NOT_FOUND = "NOT_FOUND"
    INVALID_INPUT = "INVALID_INPUT"
    PROCESSING_FAILED = "PROCESSING_FAILED"
    MODEL_ERROR = "MODEL_ERROR"
    STORAGE_ERROR = "STORAGE_ERROR"
    ALREADY_EXISTS = "ALREADY_EXISTS"
    TIMEOUT = "TIMEOUT"
    INTERNAL = "INTERNAL"


_GRPC_STATUS_MAP: dict[ErrorCode, grpc.StatusCode] = {
    ErrorCode.NOT_FOUND: grpc.StatusCode.NOT_FOUND,
    ErrorCode.INVALID_INPUT: grpc.StatusCode.INVALID_ARGUMENT,
    ErrorCode.PROCESSING_FAILED: grpc.StatusCode.INTERNAL,
    ErrorCode.MODEL_ERROR: grpc.StatusCode.INTERNAL,
    ErrorCode.STORAGE_ERROR: grpc.StatusCode.INTERNAL,
    ErrorCode.ALREADY_EXISTS: grpc.StatusCode.ALREADY_EXISTS,
    ErrorCode.TIMEOUT: grpc.StatusCode.DEADLINE_EXCEEDED,
    ErrorCode.INTERNAL: grpc.StatusCode.INTERNAL,
}


class VideoAnalystError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details: dict[str, str] = details or {}
        super().__init__(message)

    @property
    def grpc_status(self) -> grpc.StatusCode:
        return _GRPC_STATUS_MAP.get(self.code, grpc.StatusCode.INTERNAL)

    def abort_context(self, context: grpc.aio.ServicerContext) -> None:
        """Abort a gRPC servicer context with the appropriate status code."""
        context.abort(self.grpc_status, self.message)


# ── Concrete subclasses ───────────────────────────────────────────────────────

class NotFoundError(VideoAnalystError):
    def __init__(self, resource: str, id: str) -> None:
        super().__init__(ErrorCode.NOT_FOUND, f"{resource} '{id}' not found")


class InvalidInputError(VideoAnalystError):
    def __init__(self, message: str, details: dict[str, str] | None = None) -> None:
        super().__init__(ErrorCode.INVALID_INPUT, message, details)


class AlreadyExistsError(VideoAnalystError):
    def __init__(self, resource: str, id: str) -> None:
        super().__init__(ErrorCode.ALREADY_EXISTS, f"{resource} '{id}' already exists")


class ProcessingError(VideoAnalystError):
    def __init__(self, message: str, details: dict[str, str] | None = None) -> None:
        super().__init__(ErrorCode.PROCESSING_FAILED, message, details)


class ModelError(VideoAnalystError):
    def __init__(self, model_name: str, message: str) -> None:
        super().__init__(ErrorCode.MODEL_ERROR, f"[{model_name}] {message}")


class StorageError(VideoAnalystError):
    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.STORAGE_ERROR, message)

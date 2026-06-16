from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

import grpc
import grpc.aio
import structlog

log = structlog.get_logger(__name__)


class LoggingInterceptor(grpc.aio.ServerInterceptor):
    """Logs every RPC call with method, streaming type, duration, and outcome."""

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler]],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        handler = await continuation(handler_call_details)
        if handler is None:
            return handler

        method = handler_call_details.method
        req_s = handler.request_streaming
        res_s = handler.response_streaming

        # Each branch defines its own coroutine/async-generator so that
        # a function never mixes `yield` with `return <value>`.

        if req_s and res_s:
            orig = handler.stream_stream

            async def _bidi(req_iter: Any, ctx: Any) -> Any:
                t0 = time.perf_counter()
                log.info("rpc_start", method=method, type="bidi_stream")
                try:
                    async for item in orig(req_iter, ctx):
                        yield item
                    log.info("rpc_ok", method=method, ms=f"{(time.perf_counter()-t0)*1000:.1f}")
                except Exception as exc:
                    log.error("rpc_error", method=method, error=str(exc))
                    raise

            return handler._replace(stream_stream=_bidi)

        elif req_s:
            orig = handler.stream_unary

            async def _client_stream(req_iter: Any, ctx: Any) -> Any:
                t0 = time.perf_counter()
                log.info("rpc_start", method=method, type="client_stream")
                try:
                    result = await orig(req_iter, ctx)
                    log.info("rpc_ok", method=method, ms=f"{(time.perf_counter()-t0)*1000:.1f}")
                    return result
                except Exception as exc:
                    log.error("rpc_error", method=method, error=str(exc))
                    raise

            return handler._replace(stream_unary=_client_stream)

        elif res_s:
            orig = handler.unary_stream

            async def _server_stream(req: Any, ctx: Any) -> Any:
                t0 = time.perf_counter()
                log.info("rpc_start", method=method, type="server_stream")
                try:
                    async for item in orig(req, ctx):
                        yield item
                    log.info("rpc_ok", method=method, ms=f"{(time.perf_counter()-t0)*1000:.1f}")
                except Exception as exc:
                    log.error("rpc_error", method=method, error=str(exc))
                    raise

            return handler._replace(unary_stream=_server_stream)

        else:
            orig = handler.unary_unary

            async def _unary(req: Any, ctx: Any) -> Any:
                t0 = time.perf_counter()
                log.info("rpc_start", method=method, type="unary")
                try:
                    result = await orig(req, ctx)
                    log.info("rpc_ok", method=method, ms=f"{(time.perf_counter()-t0)*1000:.1f}")
                    return result
                except Exception as exc:
                    log.error("rpc_error", method=method, error=str(exc))
                    raise

            return handler._replace(unary_unary=_unary)


class ErrorHandlingInterceptor(grpc.aio.ServerInterceptor):
    """Translates VideoAnalystError into the correct gRPC status code."""

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler]],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        from src.core.exceptions import VideoAnalystError

        handler = await continuation(handler_call_details)
        if handler is None:
            return handler

        req_s = handler.request_streaming
        res_s = handler.response_streaming

        if req_s and res_s:
            orig = handler.stream_stream

            async def _bidi(req_iter: Any, ctx: Any) -> Any:
                try:
                    async for item in orig(req_iter, ctx):
                        yield item
                except VideoAnalystError as e:
                    await ctx.abort(e.grpc_status, e.message)
                except Exception as e:
                    log.exception("unhandled", error=str(e))
                    await ctx.abort(grpc.StatusCode.INTERNAL, "Internal server error")

            return handler._replace(stream_stream=_bidi)

        elif req_s:
            orig = handler.stream_unary

            async def _client_stream(req_iter: Any, ctx: Any) -> Any:
                try:
                    return await orig(req_iter, ctx)
                except VideoAnalystError as e:
                    await ctx.abort(e.grpc_status, e.message)
                except Exception as e:
                    log.exception("unhandled", error=str(e))
                    await ctx.abort(grpc.StatusCode.INTERNAL, "Internal server error")

            return handler._replace(stream_unary=_client_stream)

        elif res_s:
            orig = handler.unary_stream

            async def _server_stream(req: Any, ctx: Any) -> Any:
                try:
                    async for item in orig(req, ctx):
                        yield item
                except VideoAnalystError as e:
                    await ctx.abort(e.grpc_status, e.message)
                except Exception as e:
                    log.exception("unhandled", error=str(e))
                    await ctx.abort(grpc.StatusCode.INTERNAL, "Internal server error")

            return handler._replace(unary_stream=_server_stream)

        else:
            orig = handler.unary_unary

            async def _unary(req: Any, ctx: Any) -> Any:
                try:
                    return await orig(req, ctx)
                except VideoAnalystError as e:
                    await ctx.abort(e.grpc_status, e.message)
                except Exception as e:
                    log.exception("unhandled", error=str(e))
                    await ctx.abort(grpc.StatusCode.INTERNAL, "Internal server error")

            return handler._replace(unary_unary=_unary)

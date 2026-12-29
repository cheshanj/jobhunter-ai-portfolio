"""ASGI request-body limits for parser-sensitive upload endpoints."""
from __future__ import annotations

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.errors import error_response


# Multipart framing is small, but it is attacker-controlled. Bound it separately
# so a valid maximum-size resume still fits without allowing unlimited headers or
# extra form parts to reach Starlette's multipart parser.
DEFAULT_MULTIPART_OVERHEAD_BYTES = 256 * 1024
_RESUME_IMPORT_PATHS = frozenset({"/api/resume/import", "/api/v1/resume/import"})


class ResumeUploadBodyLimitMiddleware:
    """Reject oversized resume multipart bodies before request parsing/spooling."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_upload_bytes: int,
        multipart_overhead_bytes: int = DEFAULT_MULTIPART_OVERHEAD_BYTES,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_upload_bytes + multipart_overhead_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or scope.get("path") not in _RESUME_IMPORT_PATHS
        ):
            await self.app(scope, receive, send)
            return

        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared_bytes = int(content_length)
            except ValueError:
                declared_bytes = -1
            if declared_bytes > self.max_body_bytes:
                await self._reject(scope, receive, send)
                return

        # Read and cap the raw ASGI stream before Starlette constructs UploadFile
        # objects. Replaying the bounded events preserves normal multipart parsing.
        messages: list[Message] = []
        received_bytes = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break
            received_bytes += len(message.get("body", b""))
            if received_bytes > self.max_body_bytes:
                await self._reject(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        message_index = 0

        async def replay_receive() -> Message:
            nonlocal message_index
            if message_index < len(messages):
                message = messages[message_index]
                message_index += 1
                return message
            return {"type": "http.request", "body": b"", "more_body": False}

        await self.app(scope, replay_receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            413,
            "payload_too_large",
            "Resume upload exceeds the configured request size limit.",
        )
        await response(scope, receive, send)

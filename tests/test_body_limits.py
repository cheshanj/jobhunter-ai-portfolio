"""Pure-ASGI tests for upload limits applied before multipart parsing."""
import asyncio
import json

from api.body_limits import ResumeUploadBodyLimitMiddleware


def _scope(path: str, *, content_length: int | None = None) -> dict:
    headers = []
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode("ascii")))
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("test", 1),
        "server": ("test", 80),
    }


def _run(middleware, scope, incoming):
    sent = []
    queue = list(incoming)

    async def receive():
        return queue.pop(0)

    async def send(message):
        sent.append(message)

    asyncio.run(middleware(scope, receive, send))
    return sent


def _response_json(messages):
    body = b"".join(message.get("body", b"") for message in messages)
    return json.loads(body)


def test_declared_oversize_is_rejected_before_downstream_app():
    called = False

    async def downstream(scope, receive, send):
        nonlocal called
        called = True

    middleware = ResumeUploadBodyLimitMiddleware(
        downstream, max_upload_bytes=10, multipart_overhead_bytes=5
    )
    sent = _run(middleware, _scope("/api/v1/resume/import", content_length=16), [])

    assert not called
    assert sent[0]["status"] == 413
    assert _response_json(sent)["error"]["code"] == "payload_too_large"


def test_streamed_oversize_is_rejected_before_downstream_app():
    called = False

    async def downstream(scope, receive, send):
        nonlocal called
        called = True

    middleware = ResumeUploadBodyLimitMiddleware(
        downstream, max_upload_bytes=10, multipart_overhead_bytes=5
    )
    incoming = [
        {"type": "http.request", "body": b"1234567890", "more_body": True},
        {"type": "http.request", "body": b"123456", "more_body": False},
    ]
    sent = _run(middleware, _scope("/api/resume/import"), incoming)

    assert not called
    assert sent[0]["status"] == 413
    assert _response_json(sent)["error"]["code"] == "payload_too_large"


def test_allowed_body_is_replayed_to_downstream_app():
    received = []

    async def downstream(scope, receive, send):
        received.append(await receive())
        received.append(await receive())

    middleware = ResumeUploadBodyLimitMiddleware(
        downstream, max_upload_bytes=10, multipart_overhead_bytes=5
    )
    incoming = [
        {"type": "http.request", "body": b"abc", "more_body": True},
        {"type": "http.request", "body": b"def", "more_body": False},
    ]
    sent = _run(middleware, _scope("/api/v1/resume/import"), incoming)

    assert sent == []
    assert b"".join(message["body"] for message in received) == b"abcdef"


def test_unrelated_route_is_not_preconsumed():
    receive_calls = 0

    async def downstream(scope, receive, send):
        nonlocal receive_calls
        await receive()
        receive_calls += 1

    middleware = ResumeUploadBodyLimitMiddleware(
        downstream, max_upload_bytes=1, multipart_overhead_bytes=0
    )
    incoming = [{"type": "http.request", "body": b"large", "more_body": False}]
    sent = _run(middleware, _scope("/api/v1/jobs"), incoming)

    assert sent == []
    assert receive_calls == 1

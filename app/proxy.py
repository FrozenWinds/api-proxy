"""Core proxy handler.

Forwards requests to the configured upstream URL, streams SSE responses
back to the client, and logs the full request/response lifecycle.
"""

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from app.config import settings
from app.logger import logger

# ── Hop-by-hop headers that must NOT be forwarded ─────────────
_HOP_BY_HOP = frozenset({
    "host",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
})


def _build_forward_headers(request: Request) -> dict[str, str]:
    """Build headers to forward to upstream, stripping hop-by-hop headers."""
    headers = {}
    for key, value in request.headers.items():
        if key.lower() not in _HOP_BY_HOP:
            headers[key] = value
    # Set X-Forwarded-For
    client_host = request.client.host if request.client else "unknown"
    headers.setdefault("x-forwarded-for", client_host)
    return headers


def _filter_response_headers(
    upstream_headers: Optional[dict],
) -> dict[str, str]:
    """Strip hop-by-hop headers from upstream response."""
    if not upstream_headers:
        return {}
    return {
        k: v
        for k, v in upstream_headers.items()
        if k.lower() not in _HOP_BY_HOP
    }


# ── Body truncation ───────────────────────────────────────────

def _truncate_body(body_text: str) -> str:
    """Truncate body to configured max size, appending a truncation marker."""
    max_bytes = settings.body_log_max_kb * 1024
    encoded = body_text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return body_text
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return truncated + f"\n\n[[TRUNCATED at {settings.body_log_max_kb} KB]]"


# ── Log entry builder ─────────────────────────────────────────

def _build_log_entry(
    entry_id: str,
    received_at: str,
    method: str,
    path: str,
    target_url: str,
    duration_ms: int,
    status_code: int,
    request_headers: dict,
    request_body: str,
    response_headers: Optional[dict],
    response_body: Optional[str],
    error: Optional[str] = None,
) -> dict:
    return {
        "id": entry_id,
        "received_at": received_at,
        "method": method,
        "path": path,
        "target_url": target_url,
        "duration_ms": duration_ms,
        "status_code": status_code,
        "request_headers": dict(request_headers),
        "request_body": request_body,
        "response_headers": response_headers or {},
        "response_body": response_body or "",
        "error": error,
    }


# ── Main proxy handler ────────────────────────────────────────

async def proxy_handler(request: Request, path: str):
    """Catch-all handler for /v1/{path}.

    1. Captures the incoming request (headers + body).
    2. Forwards it to the upstream URL.
    3. For SSE responses: streams chunks to client while buffering for log.
    4. For non-SSE responses: buffers full body, logs, returns.
    5. On error: logs the failure and returns 502.
    """
    entry_id = str(uuid.uuid4())
    received_at = datetime.now(timezone.utc).isoformat()
    start_time = time.monotonic()

    # ── Capture request ────────────────────────────────────
    try:
        request_body_bytes = await request.body()
    except Exception as exc:
        request_body_bytes = b""
        error = f"Failed to read request body: {exc}"

    request_body_str = _truncate_body(
        request_body_bytes.decode("utf-8", errors="replace")
    )
    request_headers = dict(request.headers)
    target_url = f"{settings.upstream_url}/{path}"
    forward_headers = _build_forward_headers(request)

    error: Optional[str] = None
    status_code = 502
    response_body_str: Optional[str] = None
    response_headers: Optional[dict] = None

    # ── Forward and capture response ───────────────────────
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=30.0)) as client:
            async with client.stream(
                method=request.method,
                url=target_url,
                headers=forward_headers,
                content=request_body_bytes,
            ) as upstream_resp:

                status_code = upstream_resp.status_code
                response_headers = dict(upstream_resp.headers)
                content_type = upstream_resp.headers.get("content-type", "")

                if "text/event-stream" in content_type:
                    return await _handle_sse(
                        upstream_resp,
                        entry_id, received_at, request.method, path, target_url,
                        start_time, request_headers, request_body_str,
                        status_code, response_headers,
                    )
                else:
                    return await _handle_normal(
                        upstream_resp,
                        entry_id, received_at, request.method, path, target_url,
                        start_time, request_headers, request_body_str,
                        status_code, response_headers,
                    )

    except httpx.ConnectError as exc:
        error = f"Upstream connection failed: {exc}"
    except httpx.TimeoutException as exc:
        error = f"Upstream timeout: {exc}"
    except Exception as exc:
        error = f"Proxy error: {exc}"

    # ── Log error entry and return 502 ─────────────────────
    duration_ms = int((time.monotonic() - start_time) * 1000)
    log_entry = _build_log_entry(
        entry_id, received_at, request.method, path, target_url,
        duration_ms, status_code,
        request_headers, request_body_str,
        None, None, error,
    )
    await logger.write(log_entry)

    return Response(
        content=json.dumps({"error": error, "proxy_id": entry_id}),
        status_code=502,
        media_type="application/json",
    )


# ── SSE streaming path ────────────────────────────────────────

async def _handle_sse(
    upstream_resp: httpx.Response,
    entry_id: str,
    received_at: str,
    method: str,
    path: str,
    target_url: str,
    start_time: float,
    request_headers: dict,
    request_body_str: str,
    status_code: int,
    response_headers: dict,
):
    """Stream SSE events to client while collecting full body for logging."""
    collected_chunks: list[bytes] = []
    error: Optional[str] = None

    async def event_generator():
        nonlocal error
        try:
            async for chunk in upstream_resp.aiter_bytes():
                collected_chunks.append(chunk)
                yield chunk
        except Exception as exc:
            error = f"Stream interrupted: {exc}"
        finally:
            full_body = b"".join(collected_chunks)
            response_body_str = _truncate_body(
                full_body.decode("utf-8", errors="replace")
            )
            duration_ms = int((time.monotonic() - start_time) * 1000)

            log_entry = _build_log_entry(
                entry_id, received_at, method, path, target_url,
                duration_ms, status_code,
                request_headers, request_body_str,
                response_headers, response_body_str,
                error,
            )
            await logger.write(log_entry)

    return StreamingResponse(
        event_generator(),
        status_code=status_code,
        headers=_filter_response_headers(response_headers),
        media_type="text/event-stream",
    )


# ── Non-streaming path ────────────────────────────────────────

async def _handle_normal(
    upstream_resp: httpx.Response,
    entry_id: str,
    received_at: str,
    method: str,
    path: str,
    target_url: str,
    start_time: float,
    request_headers: dict,
    request_body_str: str,
    status_code: int,
    response_headers: dict,
):
    """Read full response body, log, and return."""
    response_body_bytes = b""
    async for chunk in upstream_resp.aiter_bytes():
        response_body_bytes += chunk

    response_body_str = _truncate_body(
        response_body_bytes.decode("utf-8", errors="replace")
    )
    duration_ms = int((time.monotonic() - start_time) * 1000)

    log_entry = _build_log_entry(
        entry_id, received_at, method, path, target_url,
        duration_ms, status_code,
        request_headers, request_body_str,
        response_headers, response_body_str,
    )
    await logger.write(log_entry)

    return Response(
        content=response_body_bytes,
        status_code=status_code,
        headers=_filter_response_headers(response_headers),
    )
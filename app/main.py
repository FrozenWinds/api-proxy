"""FastAPI application for api-proxy.

Assembles the FastAPI app, registers routes, and manages the logger lifecycle.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.logger import logger
from app.proxy import proxy_handler

# ── Static files directory (relative to this file) ────────────
HERE = Path(__file__).parent
STATIC_DIR = HERE / "static"


# ── Lifespan ──────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.start()
    print(f"╔══════════════════════════════════════════════════╗")
    print(f"║           api-proxy is running                   ║")
    print(f"╠══════════════════════════════════════════════════╣")
    print(f"║  Proxy:   http://{settings.proxy_host}:{settings.proxy_port}/v1/...  ║")
    print(f"║  Upstream: {settings.upstream_url:<37} ║")
    print(f"║  Dashboard: http://localhost:{settings.proxy_port}/             ║")
    print(f"║  Logs:    {logger.log_dir.resolve()}                 ║")
    print(f"╚══════════════════════════════════════════════════╝")
    yield
    # Shutdown
    logger.stop()


# ── App ───────────────────────────────────────────────────────

app = FastAPI(
    title="api-proxy",
    version="1.0.0",
    lifespan=lifespan,
)


# ── Static files (dashboard assets) ──────────────────────────

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Dashboard root ────────────────────────────────────────────

@app.get("/")
async def root():
    """Serve the dashboard SPA."""
    index_path = STATIC_DIR / "index.html"
    if index_path.is_file():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"), status_code=200)
    return RedirectResponse(url="/static/index.html")


# ── API endpoints ─────────────────────────────────────────────

@app.get("/api/logs")
async def list_logs(
    limit: int = 50,
    offset: int = 0,
    method: str = "",
    path: str = "",
    status: int = 0,
):
    """Return paginated, filtered log summaries (no bodies)."""
    raw = logger.read_all(limit=0, offset=0)  # read all for filtering

    if method:
        raw = [e for e in raw if e.get("method", "").upper() == method.upper()]
    if path:
        raw = [e for e in raw if path.lower() in e.get("path", "").lower()]
    if status:
        raw = [e for e in raw if e.get("status_code") == status]

    total = len(raw)
    page = raw[offset: offset + limit]

    summaries = []
    for e in page:
        summaries.append({
            "id": e["id"],
            "received_at": e["received_at"],
            "method": e["method"],
            "path": e["path"],
            "target_url": e.get("target_url", ""),
            "status_code": e.get("status_code", 0),
            "duration_ms": e.get("duration_ms", 0),
        })

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "entries": summaries,
    }


@app.get("/api/logs/{entry_id:str}")
async def get_log_detail(entry_id: str):
    """Return a full log entry with bodies."""
    entry = logger.get_by_id(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Log entry not found")
    return entry


@app.get("/api/stats")
async def get_stats():
    """Return aggregate statistics."""
    raw = logger.read_all(limit=0)
    total = len(raw)
    if total == 0:
        return {"total": 0, "success": 0, "errors": 0, "avg_duration_ms": 0}

    success = sum(1 for e in raw if 200 <= e.get("status_code", 0) < 300)
    errors = sum(1 for e in raw if e.get("status_code", 0) >= 400 or e.get("status_code", 0) == 0)
    avg_dur = round(sum(e.get("duration_ms", 0) for e in raw) / total, 2)

    return {
        "total": total,
        "success": success,
        "errors": errors,
        "avg_duration_ms": avg_dur,
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── Proxy catch-all (registered last) ─────────────────────────

@app.api_route("/v1/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def v1_proxy(request: Request, path: str):
    """Proxy all /v1/* requests to the upstream API."""
    return await proxy_handler(request, f"v1/{path}")
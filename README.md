# 🔍 api-proxy

An HTTP API proxy that intercepts requests to an upstream LLM API (e.g., Anthropic), **logs every request/response in JSONL format**, and provides a **web dashboard** to inspect them.

```
┌─────────────┐    ┌──────────────────────┐    ┌──────────────────┐
│ Claude Code ├───►│  api-proxy :8080     ├───►│ Upstream API     │
│ (client)    │    │  Logs: proxy.jsonl   │    │ (configurable)   │
└─────────────┘    │  UI: localhost:8080   │    └──────────────────┘
                   └──────────────────────┘
```

## Features

- **Full request/response capture** — headers and bodies logged to JSONL
- **SSE streaming support** — streams responses to clients in real-time while capturing the full body for logging
- **Web dashboard** — view and filter logged requests, examine headers and bodies
- **Configurable upstream** — set the target API URL via environment variable
- **Log rotation** — automatically rotates logs when they exceed a configurable size
- **No authentication required** — the proxy passes through whatever headers it receives

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure via .env file
cp .env.example .env
# Edit .env to set your upstream URL

# 3. Start the proxy
python run.py
```

The proxy starts on `http://localhost:8085`.

- **Dashboard**: <http://localhost:8085/>
- **Proxy endpoint**: <http://localhost:8085/v1/messages>

## Configuration

All settings are environment variables (or `.env` file):

| Variable | Default | Description |
|---|---|---|
| `UPSTREAM_URL` | `https://api.anthropic.com` | Base URL for the upstream API |
| `PROXY_HOST` | `0.0.0.0` | Proxy bind address |
| `PROXY_PORT` | `8080` | Proxy port |
| `LOG_DIR` | `./logs` | Directory for JSONL log files |
| `LOG_MAX_MB` | `100` | Max log file size before rotation (MB) |
| `LOG_MAX_BACKUPS` | `5` | Number of rotated log files to keep |
| `BODY_LOG_MAX_KB` | `1024` | Truncate logged bodies to this size (KB) |

## Usage with Claude Code

Set the `ANTHROPIC_BASE_URL` environment variable to point to the proxy:

```bash
# Linux/macOS
export ANTHROPIC_BASE_URL=http://localhost:8080
claude

# Windows PowerShell
$env:ANTHROPIC_BASE_URL="http://localhost:8080"
claude
```

Or pass it as a flag:

```bash
claude --base-url http://localhost:8080
```

All requests to the Anthropic API will now flow through `api-proxy`, where you can inspect them in the dashboard.

## Dashboard

| Feature | Description |
|---|---|
| **Auto-refresh** | Polls every 5 seconds (pauses when viewing a detail) |
| **Filter** | By path substring, HTTP method, or status code |
| **Pagination** | 50 entries per page |
| **Detail view** | Click any row to see full request/response headers and bodies |
| **Collapsible sections** | Toggle headers/body visibility in the detail view |
| **Stats header** | Total requests, success/error counts, average duration |

## Log Format (JSONL)

Each line in `logs/proxy.jsonl` is a complete JSON object:

```json
{
  "id": "a1b2c3d4-...",
  "received_at": "2026-06-06T12:34:56.789Z",
  "method": "POST",
  "path": "v1/messages",
  "duration_ms": 2847,
  "status_code": 200,
  "request_headers": { "content-type": "application/json", ... },
  "request_body": "{\"model\":\"claude-sonnet-4-20250514\",...}",
  "response_headers": { "content-type": "text/event-stream", ... },
  "response_body": "data: {\"type\":\"message_start\",...}",
  "error": null
}
```

Bodies are truncated at `BODY_LOG_MAX_KB` (default 1 MB) with a `[[TRUNCATED]]` marker.

## Project Structure

```
api-proxy/
├── run.py                 # Entry point
├── requirements.txt       # Dependencies
├── .env.example           # Config template
├── app/
│   ├── main.py            # FastAPI app & route registration
│   ├── config.py          # Environment variable config
│   ├── logger.py          # Async JSONL writer with rotation
│   ├── proxy.py           # Core proxy handler (SSE + normal)
│   └── static/
│       ├── index.html     # Dashboard SPA
│       ├── style.css      # Dashboard styling
│       └── app.js         # Dashboard JS (auto-refresh, filters, detail)
└── logs/                  # Created at runtime
    └── proxy.jsonl
```

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Dashboard UI |
| `GET` | `/api/logs` | List logged requests (filtered, paginated) |
| `GET` | `/api/logs/{id}` | Full detail with bodies |
| `GET` | `/api/stats` | Aggregate statistics |
| `GET` | `/health` | Health check |
| `ANY` | `/v1/{path}` | Proxy to upstream |
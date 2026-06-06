#!/usr/bin/env python3
"""Entry point for api-proxy.

Usage:
    python run.py
"""

import uvicorn
from app.config import settings

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.proxy_host,
        port=settings.proxy_port,
        log_level="info",
        reload=False,
    )
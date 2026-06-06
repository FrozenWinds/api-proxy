"""Configuration management for api-proxy.

All settings are loaded from environment variables with sensible defaults.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    upstream_url: str
    proxy_host: str
    proxy_port: int
    log_dir: str
    log_max_mb: int
    log_max_backups: int
    body_log_max_kb: int

    def __init__(self):
        self.upstream_url = os.getenv("UPSTREAM_URL", "https://ark.cn-beijing.volces.com/api/plan").rstrip("/")
        self.proxy_host = os.getenv("PROXY_HOST", "0.0.0.0")
        self.proxy_port = int(os.getenv("PROXY_PORT", "8085"))
        self.log_dir = os.getenv("LOG_DIR", "./logs")
        self.log_max_mb = int(os.getenv("LOG_MAX_MB", "100"))
        self.log_max_backups = int(os.getenv("LOG_MAX_BACKUPS", "5"))
        self.body_log_max_kb = int(os.getenv("BODY_LOG_MAX_KB", "10240"))

    def __repr__(self) -> str:
        return (
            f"Settings(upstream_url={self.upstream_url}, "
            f"proxy_host={self.proxy_host}, proxy_port={self.proxy_port}, "
            f"log_dir={self.log_dir}, log_max_mb={self.log_max_mb})"
        )


settings = Settings()
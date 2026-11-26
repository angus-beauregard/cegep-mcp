"""Private local state and explicit configuration."""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Config:
    root: Path
    base_url: str = "https://johnabbott.omnivox.ca"
    login_mode: str = "stored-credentials"
    mark_as_read: str = "allow"
    max_requests: int = 1500
    mio_body_days: int | None = 150
    mio_details_per_run: int = 400
    mio_max_pages: int = 120
    timezone: str = "America/Montreal"
    semester: str = "current"
    interval_hours: int = 3
    jitter_minutes: int = 45
    user_agent: str | None = None
    max_sends_per_day: int = 5
    send_min_gap_seconds: int = 60
    retry_backoff: tuple[float, ...] = (0, 3, 8)
    search_depth: str = "thorough"
    min_free_bytes: int = 1024**3
    events_months_back: int = 4
    events_months_ahead: int = 2

    @classmethod
    def load(cls) -> "Config":
        os.umask(0o077)
        root = Path(os.environ.get("CEGEP_MCP_HOME", "~/.cegep-mcp")).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        for name in ("session", "data", "raw", "logs"):
            (root / name).mkdir(exist_ok=True, mode=0o700)
        path = root / "config.yaml"
        data = yaml.safe_load(path.read_text()) if path.exists() else {}
        return cls(root=root, **(data or {}))

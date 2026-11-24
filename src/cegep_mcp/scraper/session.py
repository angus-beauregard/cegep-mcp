"""Session path management. Never reads or logs session file contents."""

import os
import stat
from datetime import datetime
from pathlib import Path

BASE_DIR = Path.home() / ".cegep-mcp"
SESSION_DIR = BASE_DIR / "session"
RAW_DIR = BASE_DIR / "raw"
DOWNLOADS_DIR = RAW_DIR / "downloads"
DATA_DIR = BASE_DIR / "data"
LOG_FILE = BASE_DIR / "scrape.log"

STORAGE_STATE = SESSION_DIR / "storage_state.json"


def ensure_dirs() -> None:
    """Create ~/.cegep-mcp/ tree with mode 700."""
    for d in (BASE_DIR, SESSION_DIR, RAW_DIR, DOWNLOADS_DIR, DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)
    # Restrict the whole base to owner-only
    os.chmod(BASE_DIR, stat.S_IRWXU)


def session_status() -> dict[str, str]:
    ensure_dirs()
    state: dict[str, str] = {}
    if STORAGE_STATE.exists():
        mtime = datetime.fromtimestamp(STORAGE_STATE.stat().st_mtime)
        state["session_saved"] = mtime.isoformat(timespec="seconds")
        state["session_path"] = str(SESSION_DIR)
        state["session_state"] = "present"
    else:
        state["session_state"] = "missing — run: cegep-mcp login"
    return state

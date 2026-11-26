"""User-editable settings: validated, written to config.yaml with private permissions."""

from pathlib import Path

import yaml

from cegep_mcp.core.search import DEPTHS


def _int(low: int, high: int, nullable: bool = False):
    def check(value):
        if value is None and nullable:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"must be a whole number from {low} to {high}")
        return value

    return check


def _choice(*options: str):
    def check(value):
        if value not in options:
            raise ValueError("must be one of: " + ", ".join(options))
        return value

    return check


SCHEMA = {
    "search_depth": (_choice(*DEPTHS), "How far a search looks. thorough reads every stream."),
    "interval_hours": (_int(1, 24), "Hours between automatic refreshes."),
    "jitter_minutes": (_int(0, 59), "Random extra delay, up to this many minutes, per refresh."),
    "mark_as_read": (
        _choice("allow", "avoid"),
        "avoid: never open unread messages, so Omnivox badges stay unread.",
    ),
    "mio_body_days": (
        _int(1, 3650, nullable=True),
        "Fetch message bodies this many days back (empty = all).",
    ),
    "events_months_back": (_int(0, 12), "Class calendar months to read before this month."),
    "events_months_ahead": (_int(0, 12), "Class calendar months to read after this month."),
    "mio_details_per_run": (_int(10, 2000), "Maximum message bodies fetched per refresh."),
}


def validate(changes: dict) -> dict:
    clean = {}
    for key, value in changes.items():
        if key not in SCHEMA:
            raise ValueError(f"unknown setting: {key}")
        try:
            clean[key] = SCHEMA[key][0](value)
        except ValueError as error:
            raise ValueError(f"{key} {error}") from None
    return clean


def save(root: Path, changes: dict) -> dict:
    clean = validate(changes)
    path = root / "config.yaml"
    current = (yaml.safe_load(path.read_text()) if path.exists() else None) or {}
    current.update(clean)
    temporary = path.with_suffix(".yaml.tmp")
    temporary.write_text(yaml.safe_dump(current, sort_keys=True))
    temporary.chmod(0o600)
    temporary.replace(path)
    return current


def describe(config) -> list[dict]:
    return [
        {"key": key, "value": getattr(config, key), "help": text}
        for key, (_, text) in SCHEMA.items()
    ]

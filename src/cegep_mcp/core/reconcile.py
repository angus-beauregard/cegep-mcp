"""Compare what the portal says exists with what was listed and what we hold."""


def check(
    course: str,
    kind: str,
    expected: float | None,
    listed: float | None,
    indexed: int | None,
    tolerance: float = 0.0,
) -> dict:
    """One reconciliation row. `expected` is the portal's own count (None if it prints none),
    `listed` how many items the listing page yielded (None if the page could not be read), `indexed` how many we hold and can serve."""
    if expected is None:
        state = "unverifiable"
    elif listed is None:
        state = "read_failed"
    elif abs(listed - expected) > tolerance:
        state = "listing_mismatch"
    elif indexed is not None and indexed != listed:
        state = "not_all_indexed"
    else:
        state = "ok"
    return {
        "course": course,
        "kind": kind,
        "expected": expected,
        "listed": listed,
        "indexed": indexed,
        "state": state,
    }


def summarize(rows: list[dict]) -> dict:
    """`verified`: nothing mismatched or unreadable. `complete`: also nothing unverifiable.

    Unverifiable rows (no portal count to compare, or a drop-lowest rule) are reported as
    gaps, never counted as passes."""
    problems = [r for r in rows if r["state"] not in ("ok", "unverifiable")]
    gaps = [r for r in rows if r["state"] == "unverifiable"]
    verified = bool(rows) and not problems
    return {
        "verified": verified,
        "complete": verified and not gaps,
        "rows": rows,
        "problems": problems,
        "unverifiable": gaps,
    }

"""Per-user daily query quota, plus upload capacity derived from the registry.

Role in architecture: the check IS the increment, under one lock, so
concurrent requests cannot both pass on a stale count. A request over the
limit is refused WITHOUT being counted, so a client retrying against a 429
does not dig itself deeper. Counters reset at UTC midnight; only the current
day is ever held, so memory stays bounded however long the process runs.
"""

import threading
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from app.documents import registry
from app.models.schemas import DocumentStatus

_lock = threading.Lock()
_day = ""
_counts: dict[str, int] = {}


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _seconds_until_utc_midnight() -> int:
    now = datetime.now(UTC)
    return 86400 - (now.hour * 3600 + now.minute * 60 + now.second)


def check_quota(user: dict[str, Any]) -> None:
    """Increment-and-check; raises 429 when the daily limit is hit. Admin bypasses."""
    global _day
    if user.get("is_admin"):
        return

    limit = int(user.get("daily_query_limit", 50))
    user_id = str(user["user_id"])
    today = _today()

    with _lock:
        if _day != today:  # a new UTC day: every counter starts again
            _counts.clear()
            _day = today
        used = _counts.get(user_id, 0)
        if used >= limit:
            raise HTTPException(
                status_code=429,
                detail="daily query quota exceeded",
                headers={"Retry-After": str(_seconds_until_utc_midnight())},
            )
        _counts[user_id] = used + 1


def reset() -> None:
    """Test helper: forget every counter."""
    global _day
    with _lock:
        _counts.clear()
        _day = ""


# Statuses that occupy capacity. FAILED is excluded on purpose: a document
# that never indexed stores nothing and answers nothing, and counting it would
# let a user lock themselves out permanently by uploading a few corrupt PDFs.
_LIVE_STATUSES = frozenset(
    {
        DocumentStatus.UPLOADING,
        DocumentStatus.UPLOADED,
        DocumentStatus.PROCESSING,
        DocumentStatus.INDEXED,
    }
)


def upload_usage(owner_id: str) -> tuple[int, int]:
    """(documents, bytes) the owner currently holds, derived from the registry.

    DERIVED, NOT COUNTED — and that is the whole point.

    This used to be a stored counter, incremented on every upload and
    decremented never. It drifted from reality in three ways at once: deleting
    a document did not give the capacity back, so a user who uploaded and
    deleted ten files could never upload again; abandoned UPLOADING rows
    counted forever; and because the counter lived apart from the documents,
    resetting the documents left a counter measuring documents that no longer
    existed. That is exactly what happened in production — the counter read
    10/10 while the registry held zero rows.

    The registry is already the source of truth for what a user owns. Deriving
    the number cannot drift, because there is no second copy to drift from.
    """
    records = registry.list_for_owner(owner_id)  # excludes DELETED, expires abandoned
    live = [r for r in records if r.status in _LIVE_STATUSES]
    return len(live), sum(r.file_size for r in live)


def check_upload_quota(user: dict[str, Any], incoming_bytes: int) -> None:
    """Reject (429) if this upload would exceed the owner's capacity limits.

    Note this is a CAPACITY limit ("how much may you hold at once"), not a
    lifetime one ("how much may you ever upload"). Deleting a document frees
    the capacity immediately, which is what a user expects from a limit
    expressed in documents and bytes. Abuse of the churn that allows is
    covered by the per-day query quota above.
    """
    if user.get("is_admin"):
        return
    doc_limit = int(user.get("upload_doc_limit", 50))
    byte_limit = int(user.get("upload_bytes_limit", 200_000_000))

    count, used_bytes = upload_usage(str(user["user_id"]))

    if count >= doc_limit:
        raise HTTPException(status_code=429, detail=f"upload limit reached ({doc_limit} documents)")
    if used_bytes + incoming_bytes > byte_limit:
        raise HTTPException(
            status_code=429, detail=f"upload storage limit reached ({byte_limit} bytes)"
        )

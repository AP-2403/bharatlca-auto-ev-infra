"""Small helpers every API module shares (docs/api_conventions.md).

Assumptions:
  A-API-05  Moments (timestamptz) leave the API in one form: UTC, RFC 3339, milliseconds and a Z
            ("2026-12-09T18:01:30.198Z"), from ts() in api/http.py. A moment without a zone is read as UTC. Calendar dates
            stay "YYYY-MM-DD". The one exception is the date buckets of the database charts (GET /db/stats), which
            are written in India time with the offset spelled out (A-DB-06). The web app shows every moment in the
            visitor's own time-zone setting.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any


def ts(v: Any) -> str | None:
    """A moment as UTC RFC 3339 with milliseconds and Z (A-API-05); None stays None. A date stays YYYY-MM-DD. Text
    is read as an ISO moment first (values that other modules already turned into text); text that is not one is
    returned as it is."""
    if v is None:
        return None
    if isinstance(v, str):
        if len(v) == 10:                                  # a calendar date stays as it is
            return v
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return v
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=UTC)
        return v.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def now() -> str:
    """This moment, as ts() writes it."""
    return ts(datetime.now(UTC))  # type: ignore[return-value]

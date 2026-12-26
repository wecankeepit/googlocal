"""Event model and the error-tolerant result type.

`Res[T]` is `T | Exception`. Every handler yields it, and a handler that hits a
malformed row yields the exception instead of raising. One bad row in a large
ingest must never abort the run; it must become a queryable row in `ingest_error`
so that `select error_class, count(*)` after each export is a schema-drift report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC
from typing import Any, Protocol, TypeVar

T = TypeVar("T")
Res = T | Exception


class Event(Protocol):
    """What every parsed Takeout row must be able to tell us."""

    #: Table this event lands in.
    table: str

    def natural_key(self) -> tuple[Any, ...]:
        """Durable identity, for deduplication across exports.

        MUST be built only from fields Google cannot revise. Timestamps are
        truncated to whole seconds; coordinates are integer E7. Never include
        `accuracy`, `altitude`, `velocity`, `heading`, or any *Confidence field:
        Google strips the first four from old records over time and recomputes the
        last, so keying on them makes a re-exported row look like a new one.
        """
        ...

    def row(self) -> dict[str, Any]:
        """Column values for insert."""
        ...


@dataclass(frozen=True)
class ParseContext:
    """What a handler needs to know about the export it is reading."""

    export_id: int
    account_id: int
    #: The export's "as of" instant, as epoch seconds. Merge precedence compares
    #: this, never now(), so re-ingesting an old export cannot clobber newer data.
    export_ts: int
    relpath: str
    locale: str = "en"
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def export_ts_iso(self) -> str:
        """`export_ts` as an ISO instant, for timestamptz columns."""
        from datetime import datetime
        return datetime.fromtimestamp(self.export_ts, UTC).isoformat()

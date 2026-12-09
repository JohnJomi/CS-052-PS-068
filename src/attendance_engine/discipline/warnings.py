"""BR-10: monthly cut-off warnings, derived by replay (D-05) so run order never matters."""
from __future__ import annotations

import calendar as _cal
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from config import rules
from attendance_engine.domain.enums import WarningLevel
from attendance_engine.domain.models import WarningEvent


def month_end(year: int, month: int) -> date:
    return date(year, month, _cal.monthrange(year, month)[1])


def cutoff_dates(sem_start: date, sem_end: date, upto: tuple[int, int]) -> list[date]:
    """Last day of each month from the semester's first month through `upto` (year, month),
    each capped at the semester end (Q-07). Empty if `upto` is outside the semester's months."""
    first, last = (sem_start.year, sem_start.month), (sem_end.year, sem_end.month)
    if not (first <= upto <= last):
        return []
    out, (y, m) = [], first
    while (y, m) <= upto:
        out.append(min(month_end(y, m), sem_end))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def replay_warnings(student_id: str, overalls: Iterable[tuple[date, Optional[Decimal]]]) -> list[WarningEvent]:
    """Advance the warning state machine over (cutoff, overall%) pairs in date order.

    below WARN1_BELOW -> level 1; below WARN2_BELOW -> level 2 (W1 is then marked as passed and never
    issued later, Q-16); the PARENT_MEETING_MONTHS-th cut-off below WARN2_BELOW -> parent meeting.
    Each level is issued at most once. Cut-offs with no data (overall None) are skipped.
    """
    done: set[WarningLevel] = set()
    low_months = 0
    events: list[WarningEvent] = []

    def issue(level: WarningLevel, cutoff: date, pct: Decimal) -> None:
        done.add(level)
        events.append(WarningEvent(student_id, level, cutoff, pct))

    for cutoff, pct in sorted(overalls, key=lambda t: t[0]):
        if pct is None:
            continue
        if pct < rules.WARN2_BELOW:
            low_months += 1
            if WarningLevel.W2 not in done:
                issue(WarningLevel.W2, cutoff, pct)
                done.add(WarningLevel.W1)                       # passed, never issued afterwards
            if low_months >= rules.PARENT_MEETING_MONTHS and WarningLevel.PARENT_MEETING not in done:
                issue(WarningLevel.PARENT_MEETING, cutoff, pct)
        elif pct < rules.WARN1_BELOW and WarningLevel.W1 not in done:
            issue(WarningLevel.W1, cutoff, pct)
    return events

"""BR-08 / BR-09: classify a course percentage (diagram B)."""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from config import rules
from attendance_engine.domain.enums import CourseStatus


def br09_classify(pct: Optional[Decimal]) -> tuple[CourseStatus, int]:
    """Return (status, band_fee). Compares the ROUNDED 2-dp value (D-09).

    >= MIN_COURSE_PCT -> ELIGIBLE; inside a condonation band -> CONDONABLE (fee of that band);
    below every band -> DETAINED; None (nothing conducted) -> N/A.
    """
    if pct is None:
        return CourseStatus.NOT_APPLICABLE, 0
    if pct >= rules.MIN_COURSE_PCT:
        return CourseStatus.ELIGIBLE, 0
    for low, high, fee in rules.CONDONE_BANDS:
        if low <= pct < high:
            return CourseStatus.CONDONABLE, fee
    return CourseStatus.DETAINED, 0

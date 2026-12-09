"""BR-08 / BR-09: semester status with precedence (diagram C)."""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Optional

from config import rules
from attendance_engine.domain.enums import CourseStatus, SemesterStatus


def br08_semester_status(statuses: Iterable[CourseStatus], overall: Optional[Decimal]) -> SemesterStatus:
    """SEMESTER_DETAINED > NOT_ELIGIBLE > ELIGIBLE_WITH_CONDONATION > ELIGIBLE.

    NOT_ELIGIBLE: 1..DETAIN_SEM_AT-1 detained courses, any course still SHORT, or overall below
    MIN_OVERALL_PCT (Q-08). Courses with nothing conducted (N/A) are ignored.
    """
    statuses = list(statuses)
    detained = sum(s is CourseStatus.DETAINED for s in statuses)
    if detained >= rules.DETAIN_SEM_AT:
        return SemesterStatus.SEMESTER_DETAINED
    overall_low = overall is not None and overall < rules.MIN_OVERALL_PCT
    if detained or CourseStatus.SHORT in statuses or overall_low:
        return SemesterStatus.NOT_ELIGIBLE
    if CourseStatus.CONDONED in statuses:
        return SemesterStatus.ELIGIBLE_WITH_CONDONATION
    return SemesterStatus.ELIGIBLE

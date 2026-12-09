"""compute_snapshot: pure function of (data, requests, as_of) (D-04).

Scope note: BR-04/05/06 adjustments, BR-10 warnings and BR-11 fines are not wired in yet, so
total_fine is always 0 here.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

from attendance_engine.counting import Counter
from attendance_engine.domain.enums import CourseStatus
from attendance_engine.domain.models import CourseResult, Student, StudentSnapshot
from .condonation import apply_condonations
from .course_status import br09_classify
from .percent import pct
from .semester import br08_semester_status


def compute_snapshot(counter: Counter, student: Student, as_of: date,
                     condonation_requests: Iterable[str] = ()) -> StudentSnapshot:
    courses = sorted({e.course_id for e in counter.ds.enrollments if e.student_id == student.student_id})
    counts = {c: counter.course_counts(student, c, as_of) for c in courses}
    classified = {c: br09_classify(pct(a, n)) for c, (n, a) in counts.items()}
    final = apply_condonations(classified, condonation_requests)

    results = tuple(
        CourseResult(c, counts[c][0], counts[c][1], pct(counts[c][1], counts[c][0]), *final[c])
        for c in courses)
    live = [r for r in results if r.status is not CourseStatus.NOT_APPLICABLE]
    conducted = sum(r.conducted for r in live)
    attended = sum(r.attended for r in live)
    overall = pct(attended, conducted)  # pooled (Q-05)
    return StudentSnapshot(
        student_id=student.student_id,
        as_of=as_of,
        course_results=results,
        overall_conducted=conducted,
        overall_attended=attended,
        overall_pct=overall,
        semester_status=br08_semester_status((r.status for r in live), overall),
        total_fee=sum(r.fee for r in results),  # fees stay reported even if detained (Q-10)
        total_fine=0,
    )

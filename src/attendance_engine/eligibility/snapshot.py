"""compute_snapshot: pure function of (data, requests, as_of) (D-04).

Counts go through leave.adjust.adjusted_counts (BR-04/05/06 order, BR-07); fines via BR-11.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

from attendance_engine.counting import Counter
from attendance_engine.discipline import br11_fine
from attendance_engine.domain.enums import CourseStatus
from attendance_engine.domain.models import CourseResult, Student, StudentSnapshot
from attendance_engine.leave.adjust import Adjustments, adjusted_counts
from .condonation import apply_condonations
from .course_status import br09_classify
from .percent import pct
from .semester import br08_semester_status


def compute_snapshot(counter: Counter, student: Student, as_of: date,
                     condonation_requests: Iterable[str] = (),
                     adjustments: Adjustments = Adjustments()) -> StudentSnapshot:
    courses = sorted({e.course_id for e in counter.ds.enrollments if e.student_id == student.student_id})
    counts = {c: adjusted_counts(counter.course_slots(student, c, as_of), adjustments) for c in courses}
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
        total_fine=br11_fine(counter, student, as_of, adjustments),
    )

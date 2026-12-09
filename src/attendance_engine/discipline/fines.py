"""BR-11: fines for uninterrupted full-day absences without approved leave."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from config import rules
from attendance_engine.counting.period_counter import Counter, br03_window_start
from attendance_engine.domain.models import Student
from attendance_engine.leave.adjust import Adjustments


def approved_leave_dates(adj: Adjustments) -> frozenset:
    """Days covered by approved medical / bereavement / placement / (pool) duty leave."""
    return adj.medical_dates | adj.bereavement_dates | adj.placement_dates | adj.duty_days


def br11_fine(counter: Counter, student: Student, as_of: date, adj: Adjustments) -> int:
    """Total fine in rupees up to as_of.

    Walk calendar days from the student's counting window start. A working day is a FULL-DAY
    ABSENCE if the student has conducted periods that day and attended none of them (base BR-02).
    Streak rules: present anywhere or approved leave resets; a working day with nothing conducted
    is neutral; holidays / non-working days follow HOLIDAY_BREAKS_STREAK / SUNDAY_BREAKS_STREAK.
    Streak day >= FINE_START_DAY costs FINE_PER_DAY; total is capped at FINE_CAP.
    """
    cal = counter.cal
    by_day: dict[date, list[bool]] = defaultdict(list)
    for cid in sorted({e.course_id for e in counter.ds.enrollments if e.student_id == student.student_id}):
        for m in counter.course_slots(student, cid, as_of):
            by_day[m.date].append(m.attended)
    leave = approved_leave_dates(adj)
    start = br03_window_start(student, cal.semester.start, as_of)
    end = min(as_of, cal.semester.end)
    streak = fine = 0
    d = start
    while d <= end:
        if cal.is_working_day(d):
            flags = by_day.get(d)
            if flags:                                   # conducted periods exist for this student
                if any(flags) or d in leave:
                    streak = 0
                else:
                    streak += 1
                    if streak >= rules.FINE_START_DAY:
                        fine += rules.FINE_PER_DAY
        elif cal.is_holiday(d):
            if rules.HOLIDAY_BREAKS_STREAK:
                streak = 0
        elif rules.SUNDAY_BREAKS_STREAK:                # Sunday / non-working Saturday
            streak = 0
        d += timedelta(days=1)
    return min(fine, rules.FINE_CAP)

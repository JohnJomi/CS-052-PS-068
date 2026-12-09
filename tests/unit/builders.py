"""Tiny DataSet builders for rule tests.

Semester 2026-07-01..2026-11-20, exam start 2026-11-10 (freeze date 2026-11-03).
Handy dates: 07-06 Mon, 07-07 Tue, 07-11 Sat, 07-12 Sun, 07-13 Mon, 07-20 Mon.
"""
from datetime import date, timedelta

from attendance_engine.domain.dataset import DataSet
from attendance_engine.domain.enums import (
    AttendanceStatus as S, CalendarKind, CourseType, EntryType, ODType, Weekday,
)
from attendance_engine.counting.period_counter import SlotMark
from attendance_engine.domain.models import (
    AttendanceRecord, CalendarDay, Course, Enrollment, ODApproval, SemesterConfig,
    Student, TimetableSlot,
)

SEM = SemesterConfig(date(2026, 7, 1), date(2026, 11, 20), date(2026, 11, 10))
MON, TUE = Weekday.MON, Weekday.TUE


def student(sid="S1", section="A", entry=EntryType.REGULAR, admitted=date(2026, 7, 1), final=False):
    return Student(sid, sid, section, 3, entry, admitted, final, f"{sid}@example.com")


def slot(weekday=MON, period=1, course="C1", lab=False, section="A"):
    return TimetableSlot(section, weekday, period, course, lab)


def rec(d, period, course, sid, status=S.PRESENT, late=None):
    return AttendanceRecord(d, period, course, sid, status, late, "F1")


def holiday(d):
    return CalendarDay(d, CalendarKind.HOLIDAY)


def working_saturday(d, replaces=MON):
    return CalendarDay(d, CalendarKind.WORKING_SATURDAY, replaces)


def od(sid, d, kind=ODType.OTHER, approved=True):
    return ODApproval(sid, d, kind, approved)


def make_ds(students=None, timetable=None, attendance=(), calendar=(), od_approvals=(),
            courses=("C1",), enroll=None):
    students = students if students is not None else [student()]
    enroll = enroll if enroll is not None else [(s.student_id, c) for s in students for c in courses]
    return DataSet(
        students=tuple(students),
        courses=tuple(Course(c, c, CourseType.THEORY) for c in courses),
        enrollments=tuple(Enrollment(s, c) for s, c in enroll),
        timetable=tuple(timetable if timetable is not None else [slot()]),
        calendar=tuple(calendar),
        attendance=tuple(attendance),
        od_approvals=tuple(od_approvals),
        semester=SEM,
    )


def marks(pattern, start=date(2026, 7, 6)):
    """pattern like 'PPAA' -> one 1-period SlotMark per consecutive day starting at `start`."""
    return [SlotMark(start + timedelta(days=i), 1, 1, ch == "P") for i, ch in enumerate(pattern)]


def days(sl, i, j):
    """frozenset of the dates of slots i..j inclusive."""
    return frozenset(m.date for m in sl[i:j + 1])

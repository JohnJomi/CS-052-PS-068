"""BR-01 / BR-02 / BR-03: conducted and attended period counts per student per course.

Duty-type ODs (SPORTS/NCC/NSS/PLACEMENT) are counted ABSENT here (D-12); they are credited
later through the BR-05/06 caps in leave/adjust.py. Medical removal is also applied there.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from config import rules
from attendance_engine.calendar_svc import Calendar
from attendance_engine.domain.dataset import DataSet
from attendance_engine.domain.enums import AttendanceStatus, EntryType
from attendance_engine.domain.models import AttendanceRecord, Correction, Student


def br02_is_attended(rec: AttendanceRecord | None, plain_od_approved: bool) -> bool:
    """BR-02: P present; L present only if minutes_late <= LATE_GRACE_MIN; OD present only
    with an approval for that exact date (non-duty type); missing record = absent."""
    if rec is None:
        return False
    if rec.status is AttendanceStatus.PRESENT:
        return True
    if rec.status is AttendanceStatus.LATE:
        return rec.minutes_late is not None and rec.minutes_late <= rules.LATE_GRACE_MIN
    if rec.status is AttendanceStatus.OD:
        return plain_od_approved
    return False


def br03_window_start(student: Student, sem_start: date, as_of: date) -> date:
    """BR-03: late joiners count from admission. Lateral entry counts from admission through
    day LATERAL_WINDOW_DAYS (day = days since admission + 1, evaluated at as_of), then from
    semester start (Q-03)."""
    if student.entry_type is EntryType.LATERAL:
        day = (as_of - student.admission_date).days + 1
        if day > rules.LATERAL_WINDOW_DAYS:
            return sem_start
    return max(sem_start, student.admission_date)


@dataclass(frozen=True)
class SlotMark:
    """One conducted slot in a student's counting window, with its base BR-02 outcome."""
    date: date
    period_no: int
    weight: int
    attended: bool


class Counter:
    """Indexes a DataSet once; answers (conducted, attended) queries."""

    def __init__(self, ds: DataSet, cal: Calendar | None = None):
        self.ds = ds
        self.cal = cal or Calendar(ds)
        self._section = {s.student_id: s.section for s in ds.students}
        self._rec: dict[tuple[str, date, int, str], AttendanceRecord] = {}
        self._marked: dict[str, set[tuple[date, int, str]]] = defaultdict(set)
        for r in ds.attendance:  # a later duplicate row overrides an earlier one
            self._rec[(r.student_id, r.date, r.period_no, r.course_id)] = r
            sec = self._section.get(r.student_id)
            if sec is not None:
                self._marked[sec].add((r.date, r.period_no, r.course_id))
        self._plain_od: set[tuple[str, date]] = {
            (a.student_id, a.date) for a in ds.od_approvals if a.approved and not a.type.is_duty}
        self._cache: dict[tuple[str, date, str], list[tuple[date, int, int]]] = {}
        self._marked_days: set[tuple[str, date]] = {(r.student_id, r.date) for r in ds.attendance}
        self._corr: dict[tuple[str, date, int, str], list[Correction]] = defaultdict(list)
        self._corr_all: list[Correction] = []

    def add_correction(self, c: Correction) -> None:
        """Append an accepted correction (D-06: overlay, the attendance rows are never mutated)."""
        self._corr[(c.student_id, c.date, c.period_no, c.course_id)].append(c)
        self._corr_all.append(c)
        self._cache.clear()

    def has_mark(self, sid: str, d: date, as_of: date) -> bool:
        """True if the student has any attendance row on d (base data, or a correction logged by as_of)."""
        return (sid, d) in self._marked_days or any(
            c.student_id == sid and c.date == d and c.logged_at <= as_of for c in self._corr_all)

    def effective_record(self, sid: str, d: date, period: int, course_id: str,
                         as_of: date) -> AttendanceRecord | None:
        """The row after applying every correction logged on or before as_of, in filing order.
        A corrected LATE has no minutes on the command line: treated as within grace (D-19)."""
        rec = self._rec.get((sid, d, period, course_id))
        for c in self._corr.get((sid, d, period, course_id), ()):
            if c.logged_at <= as_of:
                late = 0 if c.new_status is AttendanceStatus.LATE else None
                rec = AttendanceRecord(d, period, course_id, sid, c.new_status, late, "CORRECTION")
        return rec

    def conducted_slots(self, section: str, as_of: date, course_id: str) -> list[tuple[date, int, int]]:
        """BR-01: (date, period_no, weight) slots of the course that faculty marked for the
        section on a working day, up to as_of. Class-level: any student's record counts (D-11)."""
        key = (section, as_of, course_id)
        if key not in self._cache:
            out = []
            marked = set(self._marked[section])
            marked.update((c.date, c.period_no, c.course_id) for c in self._corr_all
                          if c.logged_at <= as_of and self._section.get(c.student_id) == section)
            for d, period, cid in marked:
                if cid != course_id or d > as_of:
                    continue
                for slot in self.cal.timetable_for(d, section):
                    if slot.period_no == period and slot.course_id == course_id:
                        out.append((d, period, slot.weight()))
                        break
            out.sort()
            self._cache[key] = out
        return self._cache[key]

    def course_slots(self, student: Student, course_id: str, as_of: date) -> list[SlotMark]:
        """Conducted slots in the student's BR-03 window with their base BR-02 outcome."""
        start = br03_window_start(student, self.cal.semester.start, as_of)
        out = []
        for d, period, w in self.conducted_slots(student.section, as_of, course_id):
            if d < start:
                continue
            rec = self.effective_record(student.student_id, d, period, course_id, as_of)
            out.append(SlotMark(d, period, w, br02_is_attended(rec, (student.student_id, d) in self._plain_od)))
        return out

    def course_counts(self, student: Student, course_id: str, as_of: date) -> tuple[int, int]:
        """Base (conducted, attended) in periods, before any BR-04/05/06 adjustment."""
        slots = self.course_slots(student, course_id, as_of)
        return sum(m.weight for m in slots), sum(m.weight for m in slots if m.attended)

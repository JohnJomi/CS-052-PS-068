"""Working-day logic (BR-01) and the freeze date (BR-12)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from attendance_engine.domain.dataset import DataSet
from attendance_engine.domain.enums import CalendarKind, Weekday
from attendance_engine.domain.models import TimetableSlot


class Calendar:
    def __init__(self, ds: DataSet):
        self.semester = ds.semester
        self._holidays = {c.date for c in ds.calendar if c.kind is CalendarKind.HOLIDAY}
        # working Saturday -> the weekday whose timetable it follows (may be None)
        self._working_sat = {c.date: c.replaces_weekday
                             for c in ds.calendar if c.kind is CalendarKind.WORKING_SATURDAY}
        self._tt: dict[tuple[str, Weekday], list[TimetableSlot]] = defaultdict(list)
        for slot in ds.timetable:
            self._tt[(slot.section, slot.weekday)].append(slot)
        for slots in self._tt.values():
            slots.sort(key=lambda s: s.period_no)

    def is_working_day(self, d: date) -> bool:
        """BR-01: inside the semester, not a holiday, Mon-Fri or a declared working Saturday."""
        if not (self.semester.start <= d <= self.semester.end) or d in self._holidays:
            return False
        wd = Weekday.from_date(d)
        if wd is Weekday.SUN:
            return False
        if wd is Weekday.SAT:
            return d in self._working_sat
        return True

    def is_holiday(self, d: date) -> bool:
        return d in self._holidays and self.semester.start <= d <= self.semester.end

    def effective_weekday(self, d: date) -> Weekday:
        """BR-01: a working Saturday follows the timetable of the weekday it replaces."""
        if d in self._working_sat and self._working_sat[d] is not None:
            return self._working_sat[d]
        return Weekday.from_date(d)

    def timetable_for(self, d: date, section: str) -> list[TimetableSlot]:
        if not self.is_working_day(d):
            return []
        return self._tt.get((section, self.effective_weekday(d)), [])

    def freeze_date(self) -> date:
        return self.semester.freeze_date()

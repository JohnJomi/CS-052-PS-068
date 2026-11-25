"""Container for all loaded master + attendance data (no I/O)."""
from dataclasses import dataclass, field

from .models import (
    AttendanceRecord, BiometricPunch, CalendarDay, Course, Enrollment,
    ODApproval, PlacementDrive, SemesterConfig, Student, TimetableSlot,
)


@dataclass(frozen=True)
class DataSet:
    students: tuple[Student, ...]
    courses: tuple[Course, ...]
    enrollments: tuple[Enrollment, ...]
    timetable: tuple[TimetableSlot, ...]
    calendar: tuple[CalendarDay, ...]
    attendance: tuple[AttendanceRecord, ...]
    od_approvals: tuple[ODApproval, ...] = field(default_factory=tuple)
    placement_drives: tuple[PlacementDrive, ...] = field(default_factory=tuple)
    biometric: tuple[BiometricPunch, ...] = field(default_factory=tuple)
    semester: SemesterConfig = None  # type: ignore[assignment]

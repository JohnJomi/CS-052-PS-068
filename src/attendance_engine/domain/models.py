"""Frozen domain dataclasses (architecture §6.3). No I/O lives here."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from config import rules
from .enums import (
    ApplicationStatus,
    AttendanceStatus,
    CalendarKind,
    CourseStatus,
    CourseType,
    EntryType,
    ODType,
    SemesterStatus,
    WarningLevel,
    Weekday,
)


@dataclass(frozen=True)
class Student:
    student_id: str
    name: str
    section: str
    year: int
    entry_type: EntryType
    admission_date: date
    is_final_year: bool
    parent_email: str


@dataclass(frozen=True)
class Course:
    course_id: str
    name: str
    type: CourseType


@dataclass(frozen=True)
class Enrollment:
    student_id: str
    course_id: str


@dataclass(frozen=True)
class TimetableSlot:
    section: str
    weekday: Weekday
    period_no: int
    course_id: str
    is_lab: bool

    def weight(self) -> int:
        """BR-01: a lab session counts as LAB_WEIGHT periods."""
        return rules.LAB_WEIGHT if self.is_lab else 1


@dataclass(frozen=True)
class CalendarDay:
    date: date
    kind: CalendarKind
    replaces_weekday: Optional[Weekday] = None


@dataclass(frozen=True)
class SemesterConfig:
    start: date
    end: date
    exam_start: date

    def freeze_date(self) -> date:
        """BR-12: exam_start - FREEZE_DAYS. Filing on this date is allowed (Q-09)."""
        return self.exam_start - timedelta(days=rules.FREEZE_DAYS)


@dataclass(frozen=True)
class AttendanceRecord:
    date: date
    period_no: int
    course_id: str
    student_id: str
    status: AttendanceStatus
    minutes_late: Optional[int] = None
    marked_by: str = ""


@dataclass(frozen=True)
class ODApproval:
    student_id: str
    date: date
    type: ODType
    approved: bool


@dataclass(frozen=True)
class PlacementDrive:
    date: date
    drive_name: str


@dataclass(frozen=True)
class BiometricPunch:
    student_id: str
    date: date
    time: str
    direction: str


# ---- Applications (event-sourced, D-06) ----

@dataclass(frozen=True)
class Application:
    id: int
    student_id: str
    filed_date: date
    status: ApplicationStatus
    reason_code: Optional[str] = None


@dataclass(frozen=True)
class MedicalApplication(Application):
    from_date: date = None  # type: ignore[assignment]
    to_date: date = None  # type: ignore[assignment]
    cert_ref: str = ""


@dataclass(frozen=True)
class DutyApplication(Application):
    type: ODType = ODType.SPORTS
    date: date = None  # type: ignore[assignment]


@dataclass(frozen=True)
class BereavementApplication(Application):
    from_date: date = None  # type: ignore[assignment]
    days: int = 0

    def covered_dates(self) -> list[date]:
        return [self.from_date + timedelta(days=i) for i in range(self.days)]


@dataclass(frozen=True)
class CondonationApplication(Application):
    course_id: str = ""


@dataclass(frozen=True)
class Correction:
    student_id: str
    date: date
    period_no: int
    course_id: str
    new_status: AttendanceStatus
    reason: str
    by_principal: bool
    logged_at: date


# ---- Computed results ----

@dataclass(frozen=True)
class CourseResult:
    course_id: str
    conducted: int
    attended: int
    pct: Optional[Decimal]
    status: CourseStatus
    fee: int = 0


@dataclass(frozen=True)
class StudentSnapshot:
    student_id: str
    as_of: date
    course_results: tuple[CourseResult, ...]
    overall_conducted: int
    overall_attended: int
    overall_pct: Optional[Decimal]
    semester_status: SemesterStatus
    total_fee: int
    total_fine: int
    flags: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class WarningEvent:
    student_id: str
    level: WarningLevel
    cutoff_date: date
    overall_pct: Decimal

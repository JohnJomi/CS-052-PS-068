"""Enumerations used across the domain (architecture §4, §6.3, §6.4)."""
from enum import Enum


class EntryType(str, Enum):
    REGULAR = "REGULAR"
    LATERAL = "LATERAL"


class CourseType(str, Enum):
    THEORY = "THEORY"
    LAB = "LAB"


class Weekday(str, Enum):
    MON = "MON"
    TUE = "TUE"
    WED = "WED"
    THU = "THU"
    FRI = "FRI"
    SAT = "SAT"
    SUN = "SUN"

    @classmethod
    def from_date(cls, d) -> "Weekday":
        return list(cls)[d.weekday()]


class CalendarKind(str, Enum):
    HOLIDAY = "HOLIDAY"
    WORKING_SATURDAY = "WORKING_SATURDAY"
    SEM_START = "SEM_START"
    SEM_END = "SEM_END"
    EXAM_START = "EXAM_START"


class AttendanceStatus(str, Enum):
    PRESENT = "P"
    ABSENT = "A"
    LATE = "L"
    OD = "OD"


class ODType(str, Enum):
    SPORTS = "SPORTS"
    NCC = "NCC"
    NSS = "NSS"
    PLACEMENT = "PLACEMENT"
    OTHER = "OTHER"

    @property
    def is_duty(self) -> bool:
        """Duty types are credited only via BR-05/06 caps (Q-17, D-12)."""
        return self is not ODType.OTHER


class ApplicationStatus(str, Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class CourseStatus(str, Enum):
    ELIGIBLE = "ELIGIBLE"
    CONDONABLE = "CONDONABLE"
    CONDONED = "CONDONED"
    SHORT = "SHORT"
    DETAINED = "DETAINED"
    NOT_APPLICABLE = "N/A"


class SemesterStatus(str, Enum):
    """Ordered by precedence, highest first (diagram C)."""
    SEMESTER_DETAINED = "SEMESTER_DETAINED"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    ELIGIBLE_WITH_CONDONATION = "ELIGIBLE_WITH_CONDONATION"
    ELIGIBLE = "ELIGIBLE"


class WarningLevel(int, Enum):
    NONE = 0
    W1 = 1
    W2 = 2
    PARENT_MEETING = 3

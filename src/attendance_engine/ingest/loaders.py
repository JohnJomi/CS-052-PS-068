"""CSV loaders. The ONLY place input file formats live (D-08). Schemas per §4 (ASSUMED)."""
import csv
from datetime import date
from pathlib import Path

from attendance_engine.domain.dataset import DataSet
from attendance_engine.domain.enums import (
    AttendanceStatus, CalendarKind, CourseType, EntryType, ODType, Weekday,
)
from attendance_engine.domain.errors import InputFileError
from attendance_engine.domain.models import (
    AttendanceRecord, BiometricPunch, CalendarDay, Course, Enrollment,
    ODApproval, PlacementDrive, SemesterConfig, Student, TimetableSlot,
)


def _yn(v: str) -> bool:
    return v.strip().upper() == "Y"


def _date(v: str) -> date:
    return date.fromisoformat(v.strip())


def _rows(path: Path, required: list[str]):
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            missing = [c for c in required if c not in (reader.fieldnames or [])]
            if missing:
                raise InputFileError(f"{path.name}: missing columns {missing}")
            for i, row in enumerate(reader, start=2):
                try:
                    yield {k: (v or "").strip() for k, v in row.items()}
                except Exception as e:  # pragma: no cover
                    raise InputFileError(f"{path.name}:{i}: {e}")
    except OSError as e:
        raise InputFileError(f"cannot read {path}: {e}")


def _build(path: Path, required: list[str], make):
    out = []
    for i, row in enumerate(_rows(path, required), start=2):
        try:
            out.append(make(row))
        except (ValueError, KeyError) as e:
            raise InputFileError(f"{path.name}:{i}: bad value ({e})")
    return tuple(out)


def load_students(path: Path):
    return _build(path, ["student_id", "name", "section", "year", "entry_type",
                         "admission_date", "is_final_year", "parent_email"],
                  lambda r: Student(r["student_id"], r["name"], r["section"], int(r["year"]),
                                    EntryType(r["entry_type"].upper()), _date(r["admission_date"]),
                                    _yn(r["is_final_year"]), r["parent_email"]))


def load_courses(path: Path):
    return _build(path, ["course_id", "name", "type"],
                  lambda r: Course(r["course_id"], r["name"], CourseType(r["type"].upper())))


def load_enrollments(path: Path):
    return _build(path, ["student_id", "course_id"],
                  lambda r: Enrollment(r["student_id"], r["course_id"]))


def load_timetable(path: Path):
    return _build(path, ["section", "weekday", "period_no", "course_id", "is_lab"],
                  lambda r: TimetableSlot(r["section"], Weekday(r["weekday"].upper()),
                                          int(r["period_no"]), r["course_id"], _yn(r["is_lab"])))


def load_calendar(path: Path):
    def make(r):
        rep = r.get("replaces_weekday", "")
        return CalendarDay(_date(r["date"]), CalendarKind(r["kind"].upper()),
                           Weekday(rep.upper()) if rep else None)
    return _build(path, ["date", "kind"], make)


def load_attendance(path: Path):
    def make(r):
        ml = r.get("minutes_late", "")
        return AttendanceRecord(_date(r["date"]), int(r["period_no"]), r["course_id"],
                                r["student_id"], AttendanceStatus(r["status"].upper()),
                                int(ml) if ml else None, r.get("marked_by", ""))
    return _build(path, ["date", "period_no", "course_id", "student_id", "status"], make)


def load_od_approvals(path: Path):
    return _build(path, ["student_id", "date", "type", "approved"],
                  lambda r: ODApproval(r["student_id"], _date(r["date"]),
                                       ODType(r["type"].upper()), _yn(r["approved"])))


def load_placement_drives(path: Path):
    return _build(path, ["date", "drive_name"],
                  lambda r: PlacementDrive(_date(r["date"]), r["drive_name"]))


def load_biometric(path: Path):
    return _build(path, ["student_id", "date", "time", "direction"],
                  lambda r: BiometricPunch(r["student_id"], _date(r["date"]), r["time"],
                                           r["direction"].upper()))


def semester_from_calendar(calendar) -> SemesterConfig:
    def first(kind):
        ds = [c.date for c in calendar if c.kind is kind]
        if not ds:
            raise InputFileError(f"calendar.csv: no {kind.value} row")
        return min(ds)
    return SemesterConfig(first(CalendarKind.SEM_START), first(CalendarKind.SEM_END),
                          first(CalendarKind.EXAM_START))


def load_all(data_dir) -> DataSet:
    d = Path(data_dir)
    calendar = load_calendar(d / "calendar.csv")
    optional = lambda name, fn: fn(d / name) if (d / name).exists() else ()
    return DataSet(
        students=load_students(d / "students.csv"),
        courses=load_courses(d / "courses.csv"),
        enrollments=load_enrollments(d / "enrollments.csv"),
        timetable=load_timetable(d / "timetable.csv"),
        calendar=calendar,
        attendance=load_attendance(d / "attendance.csv"),
        od_approvals=optional("od_approvals.csv", load_od_approvals),
        placement_drives=optional("placement_drives.csv", load_placement_drives),
        biometric=optional("biometric.csv", load_biometric),
        semester=semester_from_calendar(calendar),
    )

from datetime import date
from pathlib import Path

import pytest

from attendance_engine.domain.enums import AttendanceStatus, CalendarKind, ODType, Weekday
from attendance_engine.domain.errors import ErrorCode, InputFileError
from attendance_engine.ingest.command_parser import parse_commands, parse_line
from attendance_engine.ingest.loaders import load_all, load_students

FIX = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture(scope="module")
def ds():
    return load_all(FIX / "data")


def test_load_all_counts(ds):
    assert len(ds.students) == 4
    assert len(ds.courses) == 3
    assert len(ds.enrollments) == 10
    assert len(ds.attendance) == 6


def test_student_fields_parsed(ds):
    s = {x.student_id: x for x in ds.students}
    assert s["S003"].is_final_year is True
    assert s["S004"].entry_type.value == "LATERAL"
    assert s["S004"].admission_date == date(2026, 7, 20)


def test_timetable_lab_flag(ds):
    labs = [t for t in ds.timetable if t.is_lab]
    assert len(labs) == 1 and labs[0].weekday is Weekday.TUE


def test_calendar_and_semester(ds):
    sat = [c for c in ds.calendar if c.kind is CalendarKind.WORKING_SATURDAY][0]
    assert sat.replaces_weekday is Weekday.MON
    assert ds.semester.freeze_date() == date(2026, 11, 3)


def test_attendance_late_minutes_and_status(ds):
    late = [a for a in ds.attendance if a.status is AttendanceStatus.LATE]
    assert {a.minutes_late for a in late} == {10, 11}
    od = [a for a in ds.attendance if a.status is AttendanceStatus.OD][0]
    assert od.minutes_late is None


def test_optional_files(ds):
    assert ds.od_approvals[0].type is ODType.SPORTS
    assert ds.biometric == ()  # file absent


def test_missing_file_raises_input_error(tmp_path):
    with pytest.raises(InputFileError):
        load_students(tmp_path / "nope.csv")


def test_missing_column_raises(tmp_path):
    p = tmp_path / "students.csv"
    p.write_text("student_id,name\nS1,x\n")
    with pytest.raises(InputFileError):
        load_students(p)


def test_bad_date_value_raises(tmp_path):
    p = tmp_path / "students.csv"
    p.write_text("student_id,name,section,year,entry_type,admission_date,is_final_year,parent_email\n"
                 "S1,x,A,3,REGULAR,not-a-date,N,e\n")
    with pytest.raises(InputFileError):
        load_students(p)


def test_parse_fixture_commands():
    good, errs = parse_commands(FIX / "commands.txt")
    assert [c.name for c in good] == ["APPLY_MEDICAL", "APPLY_CONDONATION",
                                      "REPORT_ELIGIBILITY", "RUN_WARNINGS"]
    assert errs == []
    assert good[0].args["cert"] == "MC123"
    assert good[0].filed_date == date(2026, 7, 20)


def test_comments_and_blank_lines_skipped(tmp_path):
    p = tmp_path / "c.txt"
    p.write_text("# c\n\n2026-10-31 | RUN_WARNINGS | month=2026-10\n")
    good, errs = parse_commands(p)
    assert len(good) == 1 and not errs


@pytest.mark.parametrize("line", [
    "garbage",
    "2026-13-45 | RUN_WARNINGS | month=2026-10",
    "2026-10-31 | NOPE | a=b",
    "2026-10-31 | RUN_WARNINGS | month",
    "2026-10-31 | APPLY_CONDONATION | student=S1",
    "2026-10-31 | REPORT_ELIGIBILITY | asof=2026-10-31",
])
def test_bad_lines_become_e_bad_cmd_and_do_not_stop_run(tmp_path, line):
    p = tmp_path / "c.txt"
    p.write_text(line + "\n2026-10-31 | RUN_WARNINGS | month=2026-10\n")
    good, errs = parse_commands(p)
    assert len(good) == 1 and len(errs) == 1
    assert errs[0].error.code is ErrorCode.BAD_CMD
    assert errs[0].line_no == 1


def test_missing_cert_is_not_a_parse_error():
    cmd = parse_line(1, "2026-07-20 | APPLY_MEDICAL | student=S1 from=2026-07-14 to=2026-07-16")
    assert "cert" not in cmd.args  # rejected later as E-NO-CERT


def test_unreadable_command_file():
    with pytest.raises(InputFileError):
        parse_commands("/nonexistent/commands.txt")

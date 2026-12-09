"""REPORT_REGISTER and REPORT_SHORTAGE."""
import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from builders import make_ds, rec, slot, student, MON
from attendance_engine.domain.enums import AttendanceStatus as S
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.main import main
from attendance_engine.reports import periods_short, write_register, write_shortage
from attendance_engine.runner import Runner

FIX = Path(__file__).resolve().parents[1] / "fixtures"
MONDAYS = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(20)]
ASOF = date(2026, 11, 30)


# ---- periods_short ----
@pytest.mark.parametrize("attended,conducted,expected", [
    (14, 20, 1), (15, 20, 0), (0, 0, 0), (7, 10, 1), (3, 4, 0), (74, 100, 1), (0, 4, 3), (20, 20, 0)])
def test_periods_short(attended, conducted, expected):
    assert periods_short(attended, conducted) == expected


# ---- fixture dataset: S1 70%, S2 100%, S3 not enrolled in C2, S4 nothing conducted in C3 ----
def build():
    tt = [slot(MON, 1, "C1"), slot(MON, 2, "C2")]
    students = [student("S1"), student("S2"), student("S3"), student("S9", section="B")]
    rows = []
    for i, d in enumerate(MONDAYS):
        rows += [rec(d, 1, "C1", "S1", S.PRESENT if i < 14 else S.ABSENT), rec(d, 1, "C1", "S2"), rec(d, 1, "C1", "S3"),
                 rec(d, 2, "C2", "S1"), rec(d, 2, "C2", "S2")]
    enroll = [("S1", "C1"), ("S1", "C2"), ("S2", "C1"), ("S2", "C2"), ("S3", "C1"), ("S3", "C3"), ("S9", "C1")]
    return make_ds(students=students, timetable=tt, attendance=rows, courses=("C1", "C2", "C3"), enroll=enroll)


def run(*lines):
    r = Runner(build())
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def table(path):
    return list(csv.reader(path.open()))


# ---- register ----
def test_register_layout_blanks_and_na(tmp_path):
    r = run(f"{ASOF} | REPORT_REGISTER | section=A asof={ASOF}")
    write_register(tmp_path / "r.csv", r.registers[("A", ASOF)], {"S1": "S1", "S2": "S2", "S3": "S3"})
    rows = table(tmp_path / "r.csv")
    assert rows[0] == ["student_id", "name", "C1", "C2", "C3", "overall"]
    by = {row[0]: row for row in rows[1:]}
    assert by["S1"][2:] == ["70.00", "100.00", "", "85.00"]          # C3 not enrolled -> blank
    assert by["S2"][2:] == ["100.00", "100.00", "", "100.00"]
    assert by["S3"][2:] == ["100.00", "", "N/A", "100.00"]           # C3 enrolled but nothing conducted -> N/A
    assert [row[0] for row in rows[1:]] == ["S1", "S2", "S3"]        # sorted, section B excluded


def test_register_never_prints_floats_with_exponent(tmp_path):
    r = run(f"{ASOF} | REPORT_REGISTER | section=A asof={ASOF}")
    write_register(tmp_path / "r.csv", r.registers[("A", ASOF)], {})
    text = (tmp_path / "r.csv").read_text()
    assert "E+" not in text and "e-" not in text


# ---- shortage ----
def test_shortage_lists_only_below_75_with_periods_short(tmp_path):
    r = run(f"{ASOF} | REPORT_SHORTAGE | section=A asof={ASOF}")
    write_shortage(tmp_path / "s.csv", r.shortages[ASOF].values())
    rows = table(tmp_path / "s.csv")
    assert rows[0] == ["student_id", "course_id", "conducted", "attended", "pct", "status", "periods_short"]
    assert rows[1:] == [["S1", "C1", "20", "14", "70.00", "SHORT", "1"]]   # overall 85% not listed


def test_shortage_includes_overall_line_when_overall_is_low(tmp_path):
    ds = make_ds(students=[student("S1")], timetable=[slot(MON, 1, "C1")],
                 attendance=[rec(d, 1, "C1", "S1", S.PRESENT if i < 6 else S.ABSENT) for i, d in enumerate(MONDAYS[:10])])
    r = Runner(ds)
    r.run([parse_line(1, f"{ASOF} | REPORT_SHORTAGE | section=A asof={ASOF}")])
    write_shortage(tmp_path / "s.csv", r.shortages[ASOF].values())
    rows = table(tmp_path / "s.csv")[1:]
    assert [row[1] for row in rows] == ["C1", "OVERALL"] and rows[1][-1] == "2"   # need 8 of 10, has 6


def test_exactly_75_is_not_a_shortage(tmp_path):
    ds = make_ds(students=[student("S1")], timetable=[slot(MON, 1, "C1")],
                 attendance=[rec(d, 1, "C1", "S1", S.PRESENT if i < 3 else S.ABSENT) for i, d in enumerate(MONDAYS[:4])])
    r = Runner(ds)
    r.run([parse_line(1, f"{ASOF} | REPORT_SHORTAGE | section=A asof={ASOF}")])
    write_shortage(tmp_path / "s.csv", r.shortages[ASOF].values())
    assert table(tmp_path / "s.csv")[1:] == []


def test_shortage_header_only_when_nobody_is_short(tmp_path):
    write_shortage(tmp_path / "s.csv", [])
    assert len(table(tmp_path / "s.csv")) == 1


# ---- errors ----
def test_unknown_section_is_logged_for_both_reports():
    r = run(f"{ASOF} | REPORT_REGISTER | section=ZZ asof={ASOF}", f"{ASOF} | REPORT_SHORTAGE | section=ZZ asof={ASOF}",
            f"{ASOF} | REPORT_SHORTAGE | section=A asof=bad")
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-NO-STUDENT", "E-NO-STUDENT", "E-BAD-CMD"]
    assert r.registers == {} and r.shortages == {}


# ---- CLI on the shared fixtures ----
def test_cli_writes_register_and_shortage(tmp_path):
    cmds = tmp_path / "c.txt"
    cmds.write_text("2026-10-31 | REPORT_REGISTER | section=A asof=2026-10-31\n"
                    "2026-10-31 | REPORT_SHORTAGE | section=A asof=2026-10-31\n")
    assert main(["--data", str(FIX / "data"), "--commands", str(cmds), "--out", str(tmp_path / "o")]) == 0
    reg = table(tmp_path / "o" / "register_A_2026-10-31.csv")
    assert reg[0] == ["student_id", "name", "CS301", "CS302", "CS391", "overall"]
    assert reg[1] == ["S001", "Asha Rao", "100.00", "100.00", "0.00", "50.00"]
    assert reg[3][:3] == ["S003", "Chitra Nair", "100.00"] and reg[3][4] == ""        # S003 has no CS391
    short = table(tmp_path / "o" / "shortage_2026-10-31.csv")
    assert ["S001", "CS391", "2", "0", "0.00", "DETAINED", "2"] in short
    assert ["S001", "OVERALL", "4", "2", "50.00", "NOT_ELIGIBLE", "1"] in short


def test_cli_new_outputs_are_deterministic(tmp_path):
    cmds = tmp_path / "c.txt"
    cmds.write_text("2026-10-31 | REPORT_REGISTER | section=A asof=2026-10-31\n"
                    "2026-10-31 | REPORT_SHORTAGE | section=A asof=2026-10-31\n"
                    "2026-10-31 | RUN_WARNINGS | month=2026-10\n")
    for d in "ab":
        main(["--data", str(FIX / "data"), "--commands", str(cmds), "--out", str(tmp_path / d)])
    a, b = sorted((tmp_path / "a").rglob("*")), sorted((tmp_path / "b").rglob("*"))
    assert [p.name for p in a] == [p.name for p in b]
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b) if x.is_file())

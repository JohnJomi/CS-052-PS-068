"""Bonus: PERIODS_NEEDED and FLAG_BIOMETRIC."""
import csv
import dataclasses
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from builders import holiday, make_ds, rec, slot, student
from attendance_engine.bonus import flag_biometric, periods_needed
from attendance_engine.counting import Counter
from attendance_engine.domain.enums import AttendanceStatus as S
from attendance_engine.domain.models import BiometricPunch, Correction
from attendance_engine.eligibility.percent import pct
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.main import main
from attendance_engine.runner import Runner

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ASOF = date(2026, 11, 30)


# ---- periods_needed ----
def brute(attended, conducted, threshold=75):
    n = 0
    while pct(attended + n, conducted + n) < threshold:
        n += 1
    return n


def test_periods_needed_matches_brute_force_for_every_small_pair():
    for c in range(1, 61):
        for a in range(0, c + 1):
            assert periods_needed(a, c) == brute(a, c), (a, c)


@pytest.mark.parametrize("a,c,n", [(3, 4, 0), (0, 4, 12), (7, 10, 2), (14, 20, 4), (20, 20, 0), (0, 0, 0)])
def test_periods_needed_examples(a, c, n):
    assert periods_needed(a, c) == n


def test_periods_needed_uses_the_rounded_value_not_the_raw_ratio():
    # 14999/20000 = 74.995% raw -> rounds to 75.00, so nothing more is needed
    assert periods_needed(14999, 20000) == 0
    # 14997/20000 = 74.985 -> 74.99 (rounds up from .985): below 75 -> a few classes needed, matching brute force
    assert periods_needed(14997, 20000) == brute(14997, 20000) > 0


def test_periods_needed_other_threshold():
    assert periods_needed(0, 10, threshold=65) == brute(0, 10, 65) == 19


# ---- through the runner ----
def build():
    mondays = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(20)]
    return make_ds(students=[student("S1")], timetable=[slot()],
                   attendance=[rec(d, 1, "C1", "S1", S.PRESENT if i < 14 else S.ABSENT) for i, d in enumerate(mondays)])


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def test_runner_periods_needed_rows(tmp_path):
    from attendance_engine.bonus import write_periods_needed
    r = run(build(), f"{ASOF} | PERIODS_NEEDED | student=S1 asof={ASOF}")
    write_periods_needed(tmp_path / "p.csv", r.needed[ASOF].values())
    rows = list(csv.reader((tmp_path / "p.csv").open()))
    assert rows[0] == ["student_id", "course_id", "conducted", "attended", "pct", "periods_needed"]
    assert rows[1:] == [["S1", "C1", "20", "14", "70.00", "4"], ["S1", "OVERALL", "20", "14", "70.00", "4"]]


def test_runner_periods_needed_unknown_student_and_bad_date():
    r = run(build(), f"{ASOF} | PERIODS_NEEDED | student=NOPE asof={ASOF}", f"{ASOF} | PERIODS_NEEDED | student=S1 asof=x")
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-NO-STUDENT", "E-BAD-CMD"]
    assert r.needed == {}


# ---- flag_biometric ----
MON = date(2026, 7, 6)


def bio_ds(punches, attendance=(), calendar=()):
    ds = make_ds(students=[student("S1"), student("S2")], timetable=[slot()], attendance=attendance, calendar=calendar)
    return dataclasses.replace(ds, biometric=tuple(BiometricPunch(*p) for p in punches))


def flags(ds, as_of=ASOF):
    return [(p.student_id, p.date, p.time, p.direction) for p in flag_biometric(Counter(ds), as_of)]


def test_punch_without_any_mark_that_day_is_flagged():
    ds = bio_ds([("S1", MON, "09:00", "IN"), ("S1", MON, "16:00", "OUT")], attendance=[rec(MON, 1, "C1", "S2")])
    assert flags(ds) == [("S1", MON, "09:00", "IN"), ("S1", MON, "16:00", "OUT")]


def test_any_mark_even_absent_clears_the_flag():
    ds = bio_ds([("S1", MON, "09:00", "IN")], attendance=[rec(MON, 1, "C1", "S1", S.ABSENT)])
    assert flags(ds) == []


def test_marks_on_other_days_do_not_clear_the_flag():
    other = MON + timedelta(weeks=1)
    ds = bio_ds([("S1", MON, "09:00", "IN")], attendance=[rec(other, 1, "C1", "S1")])
    assert flags(ds) == [("S1", MON, "09:00", "IN")]


def test_punches_on_holidays_sundays_after_asof_or_unknown_students_are_ignored():
    sunday = MON + timedelta(days=6)
    hol = MON + timedelta(weeks=1)
    ds = bio_ds([("S1", sunday, "09:00", "IN"), ("S1", hol, "09:00", "IN"), ("S1", MON, "09:00", "IN"),
                 ("GHOST", MON, "09:00", "IN")], calendar=[holiday(hol)])
    assert flags(ds, as_of=MON - timedelta(days=1)) == []
    assert flags(ds) == [("S1", MON, "09:00", "IN")]


def test_correction_filed_by_asof_counts_as_a_mark():
    ds = bio_ds([("S1", MON, "09:00", "IN")])
    c = Counter(ds)
    c.add_correction(Correction("S1", MON, 1, "C1", S.PRESENT, "late_entry", False, date(2026, 7, 20)))
    assert [p.student_id for p in flag_biometric(c, date(2026, 7, 19))] == ["S1"]   # not yet filed
    assert flag_biometric(c, date(2026, 7, 20)) == []


def test_flags_are_sorted_deterministically():
    ds = bio_ds([("S2", MON, "09:00", "IN"), ("S1", MON + timedelta(days=1), "08:00", "IN"), ("S1", MON, "17:00", "OUT"),
                 ("S1", MON, "09:00", "IN")])
    assert [(f[0], f[1], f[2]) for f in flags(ds)] == [
        ("S1", MON, "09:00"), ("S1", MON, "17:00"), ("S1", MON + timedelta(days=1), "08:00"), ("S2", MON, "09:00")]


def test_cli_writes_biometric_flags_and_periods_needed(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(FIX / "data", data)
    (data / "biometric.csv").write_text("student_id,date,time,direction\n"
                                        "S004,2026-07-21,09:01,IN\n"      # S004 has no attendance rows at all
                                        "S001,2026-07-06,09:00,IN\n")     # S001 has a mark that day
    cmds = tmp_path / "c.txt"
    cmds.write_text("2026-10-31 | FLAG_BIOMETRIC | asof=2026-10-31\n2026-10-31 | PERIODS_NEEDED | student=S001 asof=2026-10-31\n")
    assert main(["--data", str(data), "--commands", str(cmds), "--out", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o" / "biometric_flags_2026-10-31.csv").read_text().splitlines() == [
        "student_id,date,time,direction", "S004,2026-07-21,09:01,IN"]
    needed = (tmp_path / "o" / "periods_needed_2026-10-31.csv").read_text().splitlines()
    assert "S001,OVERALL,4,2,50.00,4" in needed

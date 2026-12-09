"""BR-11: fines for uninterrupted full-day absences. Week of 2026-07-06 (Mon) is the default grid."""
from datetime import date, timedelta

import pytest

from builders import holiday, make_ds, rec, slot, student
from config import rules
from attendance_engine.counting import Counter
from attendance_engine.discipline import br11_fine
from attendance_engine.domain.enums import AttendanceStatus as S, Weekday as W
from attendance_engine.eligibility import compute_snapshot
from attendance_engine.leave.adjust import Adjustments

D0 = date(2026, 7, 6)                                # Monday
AS_OF = date(2026, 11, 15)
ALL_DAYS = [W.MON, W.TUE, W.WED, W.THU, W.FRI]
TT = [slot(w, 1, "C1") for w in ALL_DAYS]


def build(day_status, timetable=TT, calendar=(), extra_students=(), extra_rows=()):
    """day_status: {date: 'P'|'A'|None}. S0 (always present) marks every day listed so it is
    conducted; None means nobody marked it (not conducted)."""
    rows = []
    for d, st in day_status.items():
        if st is None:
            continue
        rows.append(rec(d, 1, "C1", "S0"))
        rows.append(rec(d, 1, "C1", "S1", S.PRESENT if st == "P" else S.ABSENT))
    return make_ds(students=[student("S0"), student("S1"), *extra_students], timetable=timetable,
                   attendance=rows + list(extra_rows), calendar=calendar)


def fine(ds, adj=Adjustments(), sid="S1", as_of=AS_OF):
    stu = next(s for s in ds.students if s.student_id == sid)
    return br11_fine(Counter(ds), stu, as_of, adj)


def week(pattern, start=D0):
    """'AAAPA' -> Mon..Fri statuses starting at `start` (a Monday)."""
    return {start + timedelta(days=i): ch for i, ch in enumerate(pattern)}


# ---- streak thresholds ----
@pytest.mark.parametrize("pattern,expected", [("AAPPP", 0), ("AAAPP", 100), ("AAAAP", 200), ("AAAAA", 300), ("PPPPP", 0)])
def test_fine_starts_on_third_consecutive_day(pattern, expected):
    assert fine(build(week(pattern))) == expected


def test_present_day_resets_streak():
    assert fine(build(week("AAPAA"))) == 0


def test_cap_is_two_thousand_rupees():
    days = {}
    d, n = D0, 0
    while n < 30:                                       # 30 consecutive working days, all absent
        if d.weekday() < 5:
            days[d] = "A"
            n += 1
        d += timedelta(days=1)
    assert fine(build(days)) == rules.FINE_CAP == 2000  # uncapped would be 28 * 100 = 2800


# ---- Example E: holiday ----
def example_e_ds():
    wed = D0 + timedelta(days=2)
    days = week("AAAAA")
    days.pop(wed)                                       # the holiday has no marking
    return build(days, calendar=[holiday(wed)])


def test_example_e_holiday_breaks_streak_by_default():
    assert rules.HOLIDAY_BREAKS_STREAK is True
    assert fine(example_e_ds()) == 0                    # streaks of 2 and 2


def test_example_e_holiday_neutral_gives_two_hundred(monkeypatch):
    monkeypatch.setattr(rules, "HOLIDAY_BREAKS_STREAK", False)
    assert fine(example_e_ds()) == 200                  # one streak of 4: days 3 and 4


# ---- Sunday / weekend ----
def weekend_ds():
    days = {D0 + timedelta(days=4): "A", D0 + timedelta(days=7): "A", D0 + timedelta(days=8): "A"}  # Fri, Mon, Tue
    return build(days)


def test_sunday_between_absences_is_neutral_by_default():
    assert rules.SUNDAY_BREAKS_STREAK is False
    assert fine(weekend_ds()) == 100                    # Fri, Mon, Tue = streak 3


def test_sunday_breaks_streak_when_flag_set(monkeypatch):
    monkeypatch.setattr(rules, "SUNDAY_BREAKS_STREAK", True)
    assert fine(weekend_ds()) == 0


# ---- approved leave ----
def test_approved_leave_day_resets_streak_and_is_not_fined():
    days = week("AAAAA")
    mid = D0 + timedelta(days=2)
    assert fine(build(days)) == 300
    assert fine(build(days), Adjustments(medical_dates=frozenset({mid}))) == 0     # A A [leave] A A


@pytest.mark.parametrize("field", ["medical_dates", "bereavement_dates", "placement_dates", "duty_days"])
def test_every_kind_of_approved_leave_breaks_the_streak(field):
    mid = D0 + timedelta(days=2)
    assert fine(build(week("AAAAA")), Adjustments(**{field: frozenset({mid})})) == 0


# ---- what counts as a full-day absence ----
def test_present_in_one_of_two_periods_is_not_a_full_day_absence():
    tt = [slot(w, p, c) for w in ALL_DAYS for p, c in ((1, "C1"), (2, "C2"))]
    rows = []
    for i in range(3):                                  # Mon..Wed: absent P1, present P2
        d = D0 + timedelta(days=i)
        rows += [rec(d, 1, "C1", "S0"), rec(d, 2, "C2", "S0"),
                 rec(d, 1, "C1", "S1", S.ABSENT), rec(d, 2, "C2", "S1", S.PRESENT)]
    ds = make_ds(students=[student("S0"), student("S1")], timetable=tt, attendance=rows, courses=("C1", "C2"))
    assert fine(ds) == 0


def test_day_with_nothing_conducted_is_neutral_not_a_break():
    days = week("AAAAA")
    days[D0 + timedelta(days=1)] = None                 # Tue: nobody marked
    # Mon A, Tue skipped, Wed A, Thu A, Fri A -> streak reaches 4 -> days 3 and 4 fined
    assert fine(build(days)) == 200


def test_late_beyond_grace_counts_as_absent_but_within_grace_is_present():
    rows = []
    for i, late in enumerate((11, 11, 11)):
        d = D0 + timedelta(days=i)
        rows += [rec(d, 1, "C1", "S0"), rec(d, 1, "C1", "S1", S.LATE, late)]
    assert fine(make_ds(students=[student("S0"), student("S1")], timetable=TT, attendance=rows)) == 100
    rows = [r if r.student_id == "S0" else rec(r.date, 1, "C1", "S1", S.LATE, 10) for r in rows]
    assert fine(make_ds(students=[student("S0"), student("S1")], timetable=TT, attendance=rows)) == 0


def test_days_before_a_late_joiners_admission_are_not_fined():
    s1 = student("S1", admitted=D0 + timedelta(days=2))   # admitted Wed
    days = week("AAAAA")
    ds = make_ds(students=[student("S0"), s1], timetable=TT,
                 attendance=[r for d, ch in days.items() for r in (rec(d, 1, "C1", "S0"), rec(d, 1, "C1", "S1", S.ABSENT))])
    assert fine(ds) == 100                                # only Wed, Thu, Fri count -> streak 3


def test_as_of_limits_the_fine():
    ds = build(week("AAAAA"))
    assert fine(ds, as_of=D0 + timedelta(days=2)) == 100  # through Wed: streak 3
    assert fine(ds, as_of=D0 + timedelta(days=1)) == 0


def test_fine_resumes_after_a_break_and_accumulates():
    days = {**week("AAAP"), **week("AAA", start=D0 + timedelta(days=7))}
    assert fine(build({**days})) == 200                    # 100 + 100 from two separate streaks


# ---- wiring ----
def test_snapshot_reports_total_fine():
    ds = build(week("AAAAA"))
    snap = compute_snapshot(Counter(ds), ds.students[1], AS_OF)
    assert snap.total_fine == 300


def test_report_eligibility_carries_total_fine():
    from attendance_engine.ingest.command_parser import parse_line
    from attendance_engine.runner import Runner
    ds = build(week("AAAAA"))
    r = Runner(ds)
    r.run([parse_line(1, "2026-11-15 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-15")])
    assert r.reports[AS_OF]["S1"].total_fine == 300

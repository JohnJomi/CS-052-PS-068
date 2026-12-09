"""BR-01, BR-02, BR-03."""
from datetime import date

import pytest

from builders import MON, TUE, holiday, make_ds, od, rec, slot, student, working_saturday
from attendance_engine.counting import Counter
from attendance_engine.domain.enums import AttendanceStatus as S, EntryType, ODType

D1, D2 = date(2026, 7, 6), date(2026, 7, 13)  # Mondays
END = date(2026, 10, 31)


def counts(ds, sid="S1", course="C1", as_of=END):
    c = Counter(ds)
    stu = next(s for s in ds.students if s.student_id == sid)
    return c.course_counts(stu, course, as_of)


# ---- BR-01 ----
def test_br01_unmarked_period_is_not_conducted():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1")])  # D2 has no records at all
    assert counts(ds) == (1, 1)


def test_br01_holiday_is_ignored():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1"), rec(D2, 1, "C1", "S1")],
                 calendar=[holiday(D2)])
    assert counts(ds) == (1, 1)


def test_br01_working_saturday_counts_via_replaced_weekday():
    sat = date(2026, 7, 11)
    ds = make_ds(attendance=[rec(sat, 1, "C1", "S1")], calendar=[working_saturday(sat, MON)])
    assert counts(ds) == (1, 1)


def test_br01_saturday_marking_without_working_saturday_is_ignored():
    ds = make_ds(attendance=[rec(date(2026, 7, 11), 1, "C1", "S1")])
    assert counts(ds) == (0, 0)


@pytest.mark.parametrize("status,expected", [(S.PRESENT, (2, 2)), (S.ABSENT, (2, 0))])
def test_br01_lab_counts_two_periods(status, expected):  # Example F
    ds = make_ds(timetable=[slot(TUE, 3, "C1", lab=True)],
                 attendance=[rec(date(2026, 7, 7), 3, "C1", "S1", status)])
    assert counts(ds) == expected


def test_br01_conducted_is_class_level_missing_student_record_is_absent():
    ds = make_ds(students=[student("S1"), student("S2")],
                 attendance=[rec(D1, 1, "C1", "S2")])  # only S2 marked; S1 has no row
    assert counts(ds, "S1") == (1, 0)
    assert counts(ds, "S2") == (1, 1)


def test_br01_as_of_excludes_later_dates():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1"), rec(D2, 1, "C1", "S1")])
    assert counts(ds, as_of=D1) == (1, 1)


# ---- BR-02 ----
@pytest.mark.parametrize("late,attended", [(10, 1), (11, 0), (0, 1)])
def test_br02_late_grace_boundary(late, attended):
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1", S.LATE, late)])
    assert counts(ds) == (1, attended)


def test_br02_od_with_approval_for_that_date_is_present():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1", S.OD)], od_approvals=[od("S1", D1)])
    assert counts(ds) == (1, 1)


def test_br02_od_without_approval_is_absent():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1", S.OD)])
    assert counts(ds) == (1, 0)


def test_br02_od_unapproved_or_wrong_date_is_absent():
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1", S.OD)],
                 od_approvals=[od("S1", D1, approved=False), od("S1", D2)])
    assert counts(ds) == (1, 0)


def test_br02_duty_type_od_is_not_plain_present():  # D-12, credited later via BR-05/06
    ds = make_ds(attendance=[rec(D1, 1, "C1", "S1", S.OD)], od_approvals=[od("S1", D1, ODType.SPORTS)])
    assert counts(ds) == (1, 0)


# ---- BR-03 ----
def _two_mondays(sid_other="S0"):
    """S0 (regular) marks both slots so they are conducted; S1 is the student under test."""
    return [rec(D1, 1, "C1", sid_other), rec(date(2026, 7, 20), 1, "C1", sid_other)]


def test_br03_late_joiner_ignores_slots_before_admission_and_missing_after_is_absent():
    s1 = student("S1", admitted=date(2026, 7, 13))
    ds = make_ds(students=[student("S0"), s1],
                 attendance=_two_mondays() + [rec(D2, 1, "C1", "S0")])
    # conducted: 07-06 (ignored, before admission), 07-13, 07-20; S1 has no rows -> both absent
    assert counts(ds, "S1") == (2, 0)


@pytest.mark.parametrize("as_of,expected", [
    (date(2026, 8, 18), (1, 1)),  # day 30: still counted from admission (07-20)
    (date(2026, 8, 19), (2, 1)),  # day 31: counted from semester start, 07-06 now counts
])
def test_br03_lateral_day_30_vs_31(as_of, expected):
    s1 = student("S1", entry=EntryType.LATERAL, admitted=date(2026, 7, 20))
    ds = make_ds(students=[student("S0"), s1],
                 attendance=_two_mondays() + [rec(date(2026, 7, 20), 1, "C1", "S1")])
    assert counts(ds, "S1", as_of=as_of) == expected

"""BR-07, BR-08, BR-09."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from builders import make_ds, rec, slot
from attendance_engine.counting import Counter
from attendance_engine.domain.enums import AttendanceStatus as S, CourseStatus as C, SemesterStatus as SS
from attendance_engine.eligibility import compute_snapshot
from attendance_engine.eligibility.condonation import apply_condonations
from attendance_engine.eligibility.course_status import br09_classify
from attendance_engine.eligibility.percent import pct
from attendance_engine.eligibility.semester import br08_semester_status


# ---- BR-07 ----
def test_pct_rounds_half_up_not_bankers():
    assert pct(1, 32) == D("3.13")   # 3.125 -> 3.13 (banker's rounding would give 3.12)


def test_pct_none_when_nothing_conducted():
    assert pct(0, 0) is None


def test_pct_is_exact_two_decimals():
    assert str(pct(2, 3)) == "66.67" and str(pct(3, 4)) == "75.00"


# ---- BR-08 / BR-09 boundaries ----
@pytest.mark.parametrize("value,status,fee", [
    ("75.00", C.ELIGIBLE, 0),
    ("74.99", C.CONDONABLE, 500),
    ("70.00", C.CONDONABLE, 500),
    ("69.99", C.CONDONABLE, 1000),
    ("65.00", C.CONDONABLE, 1000),
    ("64.99", C.DETAINED, 0),
])
def test_course_band_boundaries(value, status, fee):
    assert br09_classify(D(value)) == (status, fee)


def test_nothing_conducted_is_not_applicable():
    assert br09_classify(None) == (C.NOT_APPLICABLE, 0)


def test_rounded_value_is_compared_to_threshold():  # 74.995 raw -> 75.00 rounded -> eligible
    assert br09_classify(pct(14999, 20000))[0] is C.ELIGIBLE      # 74.995
    assert br09_classify(pct(74994, 100000))[0] is C.CONDONABLE   # 74.994 -> 74.99


# ---- condonation ordering ----
def classified(**pcts):
    return {k: br09_classify(D(v)) for k, v in pcts.items()}


def test_example_d_third_condonable_is_detained_and_semester_detained():
    base = classified(A="72.00", B="68.00", C="71.00", D="60.00", E="80.00", F="62.00")
    final = apply_condonations(base, ["A", "B", "C"])
    assert final["A"] == (C.CONDONED, 500)
    assert final["B"] == (C.CONDONED, 1000)
    assert final["C"] == (C.DETAINED, 0)
    status = br08_semester_status([s for s, _ in final.values()], D("70.00"))
    assert status is SS.SEMESTER_DETAINED


def test_application_order_decides_who_is_condoned():
    base = classified(A="72.00", B="68.00", C="71.00")
    final = apply_condonations(base, ["C", "B", "A"])
    assert final["C"][0] is C.CONDONED and final["B"][0] is C.CONDONED and final["A"][0] is C.DETAINED


def test_condonable_without_application_is_short():
    assert apply_condonations(classified(A="72.00"), [])["A"] == (C.SHORT, 0)


def test_requests_for_non_condonable_or_unknown_courses_are_ignored():
    final = apply_condonations(classified(A="80.00", D="60.00"), ["A", "D", "ZZ"])
    assert final["A"][0] is C.ELIGIBLE and final["D"][0] is C.DETAINED


def test_duplicate_request_uses_one_slot():
    base = classified(A="72.00", B="68.00", C="71.00")
    final = apply_condonations(base, ["A", "A", "B", "C"])
    assert [final[k][0] for k in "ABC"] == [C.CONDONED, C.CONDONED, C.DETAINED]


# ---- semester status (diagram C) ----
def test_one_detained_course_is_not_eligible_not_semester_detained():
    assert br08_semester_status([C.ELIGIBLE, C.DETAINED], D("80")) is SS.NOT_ELIGIBLE


def test_three_detained_is_semester_detention():
    assert br08_semester_status([C.DETAINED] * 3, D("50")) is SS.SEMESTER_DETAINED


def test_overall_below_75_blocks_even_if_all_courses_pass():  # Q-08
    assert br08_semester_status([C.ELIGIBLE, C.ELIGIBLE], D("74.99")) is SS.NOT_ELIGIBLE


def test_overall_exactly_75_passes():
    assert br08_semester_status([C.ELIGIBLE], D("75.00")) is SS.ELIGIBLE


def test_short_course_blocks():
    assert br08_semester_status([C.SHORT, C.ELIGIBLE], D("80")) is SS.NOT_ELIGIBLE


def test_condoned_only_is_eligible_with_condonation():
    assert br08_semester_status([C.CONDONED, C.ELIGIBLE], D("80")) is SS.ELIGIBLE_WITH_CONDONATION


def test_all_clear_is_eligible():
    assert br08_semester_status([C.ELIGIBLE], D("100")) is SS.ELIGIBLE


# ---- snapshot wiring ----
MONDAYS = [date(2026, 7, 6), date(2026, 7, 13), date(2026, 7, 20), date(2026, 7, 27)]


def _snapshot(statuses, requests=()):
    """One course, one period per Monday; student statuses per Monday."""
    ds = make_ds(attendance=[rec(d, 1, "C1", "S1", st) for d, st in zip(MONDAYS, statuses)])
    return compute_snapshot(Counter(ds), ds.students[0], date(2026, 8, 31), requests)


def test_snapshot_eligible_at_exactly_75():
    snap = _snapshot([S.PRESENT, S.PRESENT, S.PRESENT, S.ABSENT])
    assert snap.overall_pct == D("75.00") and snap.semester_status is SS.ELIGIBLE


def test_snapshot_band_condoned_fee_and_status():
    # 5 present + 2 absent of 7 Mondays = 71.43 -> CONDONABLE band 1 (Rs 500)
    days = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(7)]
    stat = [S.PRESENT] * 5 + [S.ABSENT] * 2
    ds = make_ds(attendance=[rec(d, 1, "C1", "S1", s) for d, s in zip(days, stat)])
    cnt, stu = Counter(ds), ds.students[0]
    no_app = compute_snapshot(cnt, stu, date(2026, 10, 31))
    assert no_app.course_results[0].pct == D("71.43")
    assert no_app.course_results[0].status is C.SHORT and no_app.semester_status is SS.NOT_ELIGIBLE
    with_app = compute_snapshot(cnt, stu, date(2026, 10, 31), ["C1"])
    assert with_app.course_results[0].status is C.CONDONED
    assert with_app.total_fee == 500
    # 71.43% overall < 75: condonation changes the course status, never the percentage (BR-08)
    assert with_app.overall_pct == D("71.43") and with_app.semester_status is SS.NOT_ELIGIBLE


def test_course_with_nothing_conducted_is_excluded_from_overall():
    ds = make_ds(courses=("C1", "C2"), timetable=[slot(course="C1")],
                 attendance=[rec(MONDAYS[0], 1, "C1", "S1")])
    snap = compute_snapshot(Counter(ds), ds.students[0], date(2026, 8, 31))
    by = {r.course_id: r for r in snap.course_results}
    assert by["C2"].status is C.NOT_APPLICABLE and by["C2"].pct is None
    assert snap.overall_pct == D("100.00") and snap.semester_status is SS.ELIGIBLE


def test_student_with_no_enrollments_is_not_a_crash():
    ds = make_ds(enroll=[])
    snap = compute_snapshot(Counter(ds), ds.students[0], date(2026, 8, 31))
    assert snap.overall_pct is None and snap.course_results == ()

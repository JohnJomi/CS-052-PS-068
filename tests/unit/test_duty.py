"""BR-05 sports/NCC/NSS duty (20-day pool, 10% cap), BR-06 placement duty, BR-07 order (Example A)."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from builders import days, make_ds, marks, od, rec, student
from attendance_engine.domain.enums import AttendanceStatus as S, ODType
from attendance_engine.domain.errors import CommandError, ErrorCode
from attendance_engine.domain.models import DutyApplication
from attendance_engine.eligibility.percent import pct
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.leave.adjust import Adjustments, adjusted_counts
from attendance_engine.leave.ledger import ApplicationLedger
from attendance_engine.leave.validators import validate_duty
from attendance_engine.runner import Runner

D0 = date(2026, 7, 6)
FREEZE = date(2026, 11, 3)


# ---- BR-07 order: Example A ----
def test_example_a_medical_before_duty_gives_84_31():
    # conducted 60, attended 38; 12 medical-window absents, 8 duty-day absents, 2 plain absents
    sl = marks("P" * 38 + "A" * 12 + "A" * 8 + "A" * 2)
    adj = Adjustments(medical_dates=days(sl, 38, 49), duty_days=days(sl, 50, 57))
    c, a = adjusted_counts(sl, adj)
    # medical cap floor(15%*60)=9 -> conducted 51; duty cap floor(10%*51)=5 -> 38+5=43
    assert (c, a) == (51, 43) and pct(a, c) == D("84.31")
    assert pct(a, c) != D("86.27")   # the wrong order (duty first) would give 44/51


# ---- BR-05 ----
def test_duty_credit_is_capped_at_ten_percent_of_conducted():
    sl = marks("P" * 30 + "A" * 10)                     # conducted 40 -> cap 4
    c, a = adjusted_counts(sl, Adjustments(duty_days=days(sl, 30, 39)))
    assert (c, a) == (40, 34)


def test_duty_only_credits_absent_slots():
    sl = marks("P" * 8 + "A" * 2)
    c, a = adjusted_counts(sl, Adjustments(duty_days=days(sl, 0, 9)))   # cap 1
    assert (c, a) == (10, 9)


def test_no_duty_days_means_no_credit():
    sl = marks("P" * 8 + "A" * 2)
    assert adjusted_counts(sl, Adjustments()) == (10, 8)


def test_duty_credit_is_chronological():
    sl = marks("P" * 16 + "AAAA")                      # conducted 20 -> cap 2
    first_two = days(sl, 16, 17)
    removed_dates = Adjustments(duty_days=days(sl, 16, 19))
    assert adjusted_counts(sl, removed_dates) == (20, 18)
    assert first_two <= removed_dates.duty_days


def test_duty_cap_counts_lab_periods():
    from attendance_engine.counting.period_counter import SlotMark
    sl = marks("P" * 18)
    lab = SlotMark(D0 + timedelta(days=18), 1, 2, False)
    sl.append(lab)                                       # conducted 20, cap 2 -> 2-period lab fits
    assert adjusted_counts(sl, Adjustments(duty_days=frozenset({lab.date}))) == (20, 20)


def test_medical_removed_slot_is_never_credited_as_duty():
    sl = marks("P" * 17 + "AAA")                        # conducted 20 -> medical cap 3
    both = days(sl, 17, 19)
    c, a = adjusted_counts(sl, Adjustments(medical_dates=both, duty_days=both))
    assert (c, a) == (17, 17)                            # all 3 removed, nothing left to credit


def test_duty_pool_is_first_twenty_distinct_days_chronologically():
    led = ApplicationLedger()
    for i in range(23):                                  # filed in reverse order on purpose
        led.add(DutyApplication, "S1", D0, type=ODType.SPORTS, date=D0 + timedelta(days=22 - i))
    pool = led.duty_pool_days("S1")
    assert len(pool) == 20 and pool[0] == D0 and pool[-1] == D0 + timedelta(days=19)


def test_duplicate_day_with_two_types_uses_one_pool_slot():
    led = ApplicationLedger()
    led.add(DutyApplication, "S1", D0, type=ODType.SPORTS, date=D0)
    led.add(DutyApplication, "S1", D0, type=ODType.NCC, date=D0)
    assert led.duty_pool_days("S1") == [D0]


def test_twenty_first_day_gets_no_credit_in_any_course():
    """The pool is semester-wide: a day outside the first 20 earns nothing in EITHER course."""
    from attendance_engine.counting import Counter
    from attendance_engine.eligibility import compute_snapshot
    from builders import MON, slot
    as_of = date(2026, 10, 31)
    day21 = D0 + timedelta(weeks=13)                             # Monday 2026-10-05, absent in both courses
    present = [D0 + timedelta(weeks=i) for i in range(10)]       # 10 present Mondays -> conducted 11, duty cap 1
    ds = make_ds(timetable=[slot(MON, 1, "C1"), slot(MON, 2, "C2")], courses=("C1", "C2"),
                 attendance=[rec(d, p, c, "S1") for d in present for p, c in ((1, "C1"), (2, "C2"))] +
                            [rec(day21, 1, "C1", "S1", S.ABSENT), rec(day21, 2, "C2", "S1", S.ABSENT)])

    def attended(ledger):
        snap = compute_snapshot(Counter(ds), ds.students[0], as_of, (), ledger.adjustments("S1", as_of))
        return [(r.conducted, r.attended) for r in snap.course_results]

    crowded = ApplicationLedger()                                # 20 earlier days fill the pool first
    for i in range(20):
        crowded.add(DutyApplication, "S1", D0, type=ODType.SPORTS, date=date(2026, 7, 1) + timedelta(days=i))
    crowded.add(DutyApplication, "S1", D0, type=ODType.SPORTS, date=day21)
    assert attended(crowded) == [(11, 10), (11, 10)]             # day 21 is outside the pool: no credit

    alone = ApplicationLedger()                                  # control: same day, pool not full
    alone.add(DutyApplication, "S1", D0, type=ODType.SPORTS, date=day21)
    assert attended(alone) == [(11, 11), (11, 11)]               # credited in both courses (cap 1 each)


# ---- BR-06 placement ----
def test_placement_is_uncapped():
    sl = marks("P" * 10 + "A" * 10)                      # a duty cap would allow only 2
    c, a = adjusted_counts(sl, Adjustments(placement_dates=days(sl, 10, 19)))
    assert (c, a) == (20, 20)


def test_slot_on_placement_and_duty_dates_credited_once():
    sl = marks("P" * 18 + "AA")
    both = days(sl, 18, 19)
    assert adjusted_counts(sl, Adjustments(placement_dates=both, duty_days=both)) == (20, 20)


# ---- validation ----
def v(otype, d=D0, approved=None, final=False, drives=(), pool=(), filed=date(2026, 7, 10)):
    approved = {otype} if approved is None else approved
    validate_duty(filed, FREEZE, otype, d, approved, final, set(drives), list(pool))


def code(fn, *a, **k):
    with pytest.raises(CommandError) as e:
        fn(*a, **k)
    return e.value.code


def test_duty_with_matching_approval_is_valid():
    v(ODType.SPORTS)


def test_duty_without_approval_is_e_no_od():
    assert code(v, ODType.SPORTS, approved=set()) is ErrorCode.NO_OD


def test_duty_approval_of_a_different_type_is_e_no_od():
    assert code(v, ODType.SPORTS, approved={ODType.OTHER}) is ErrorCode.NO_OD


def test_duty_after_freeze_rejected():
    assert code(v, ODType.NSS, filed=FREEZE + timedelta(days=1)) is ErrorCode.FREEZE


def test_other_is_not_a_duty_type():
    assert code(v, ODType.OTHER) is ErrorCode.BAD_CMD


def test_placement_needs_final_year_and_listed_drive():
    v(ODType.PLACEMENT, final=True, drives=[D0])
    assert code(v, ODType.PLACEMENT, final=False, drives=[D0]) is ErrorCode.NO_OD
    assert code(v, ODType.PLACEMENT, final=True, drives=[D0 + timedelta(days=1)]) is ErrorCode.NO_OD


def test_twenty_first_pool_day_is_e_cap_duty_but_earlier_day_displaces():
    pool = [D0 + timedelta(days=i) for i in range(20)]
    assert code(v, ODType.SPORTS, d=D0 + timedelta(days=30), pool=pool) is ErrorCode.CAP_DUTY
    v(ODType.SPORTS, d=D0 - timedelta(days=1), pool=pool)          # earlier day enters the pool


# ---- through the runner ----
MONDAYS = [D0 + timedelta(weeks=i) for i in range(20)]


def build(final=False, od_rows=(), drives=()):
    pattern = "P" * 14 + "A" * 6
    ds = make_ds(students=[student("S1", final=final)],
                 attendance=[rec(d, 1, "C1", "S1", S.PRESENT if ch == "P" else S.ABSENT)
                             for d, ch in zip(MONDAYS, pattern)],
                 od_approvals=od_rows)
    if drives:
        from attendance_engine.domain.models import PlacementDrive
        ds = type(ds)(**{**ds.__dict__, "placement_drives": tuple(PlacementDrive(d, "X") for d in drives)})
    return ds


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def cr(r):
    return r.reports[date(2026, 11, 30)]["S1"].course_results[0]


REPORT = "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30"


def test_runner_sports_duty_credits_up_to_ten_percent():
    rows = [od("S1", m, ODType.SPORTS) for m in MONDAYS[14:20]]
    cmds = [f"2026-10-30 | APPLY_DUTY | student=S1 type=SPORTS date={m}" for m in MONDAYS[14:20]]
    r = run(build(od_rows=rows), *cmds, REPORT)
    assert r.result.rejections == []
    assert (cr(r).conducted, cr(r).attended) == (20, 16)    # cap floor(10% of 20) = 2 of 6 absent


def test_runner_duty_not_applied_for_without_application_gets_no_credit():
    rows = [od("S1", m, ODType.SPORTS) for m in MONDAYS[14:20]]
    r = run(build(od_rows=rows), REPORT)
    assert (cr(r).conducted, cr(r).attended) == (20, 14)


def test_runner_od_record_with_approval_is_credited_only_via_cap_not_double_counted():
    mon = MONDAYS[14]
    ds = build(od_rows=[od("S1", mon, ODType.SPORTS)])
    recs = [rec(mon, 1, "C1", "S1", S.OD) if x.date == mon else x for x in ds.attendance]
    ds = type(ds)(**{**ds.__dict__, "attendance": tuple(recs)})
    r = run(ds, f"2026-10-30 | APPLY_DUTY | student=S1 type=SPORTS date={mon}", REPORT)
    assert (cr(r).conducted, cr(r).attended) == (20, 15)    # 14 present + 1 credited, never 2


def test_runner_21st_duty_day_rejected_e_cap_duty():
    base = date(2026, 7, 1)
    rows = [od("S1", base + timedelta(days=i), ODType.NCC) for i in range(21)]
    cmds = [f"2026-10-30 | APPLY_DUTY | student=S1 type=NCC date={base + timedelta(days=i)}" for i in range(21)]
    r = run(build(od_rows=rows), *cmds)
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-CAP-DUTY"]
    assert len(r.ledger.duty_pool_days("S1")) == 20


def test_runner_placement_final_year_uncapped():
    ds = build(final=True, od_rows=[od("S1", m, ODType.PLACEMENT) for m in MONDAYS[14:20]], drives=MONDAYS[14:20])
    cmds = [f"2026-10-30 | APPLY_DUTY | student=S1 type=PLACEMENT date={m}" for m in MONDAYS[14:20]]
    r = run(ds, *cmds, REPORT)
    assert r.result.rejections == [] and (cr(r).conducted, cr(r).attended) == (20, 20)


def test_runner_placement_non_final_year_rejected_and_no_credit():
    ds = build(final=False, od_rows=[od("S1", MONDAYS[14], ODType.PLACEMENT)], drives=[MONDAYS[14]])
    r = run(ds, f"2026-10-30 | APPLY_DUTY | student=S1 type=PLACEMENT date={MONDAYS[14]}", REPORT)
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-NO-OD"]
    assert cr(r).attended == 14


def test_runner_duty_bad_inputs():
    r = run(build(),
            "2026-10-30 | APPLY_DUTY | student=NOPE type=SPORTS date=2026-07-06",
            "2026-10-30 | APPLY_DUTY | student=S1 type=CHESS date=2026-07-06",
            "2026-10-30 | APPLY_DUTY | student=S1 type=SPORTS date=junk",
            "2026-10-30 | APPLY_DUTY | student=S1 type=SPORTS date=2026-07-06")
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-NO-STUDENT", "E-BAD-CMD", "E-BAD-CMD", "E-NO-OD"]

"""BR-04 medical leave (validation, removal order, cap) and BR-07 ordering examples B/C."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from builders import MON, holiday, make_ds, rec, slot, student, working_saturday
from attendance_engine.counting.period_counter import SlotMark
from attendance_engine.domain.enums import AttendanceStatus as S
from attendance_engine.domain.errors import CommandError, ErrorCode
from attendance_engine.eligibility.percent import pct
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.leave.adjust import Adjustments, adjusted_counts, br04_medical_removal
from attendance_engine.leave.validators import validate_medical
from attendance_engine.runner import Runner

D0 = date(2026, 7, 6)
FREEZE = date(2026, 11, 3)


def marks(pattern, start=D0):
    """pattern like 'PPAA' -> one 1-period SlotMark per consecutive day."""
    return [SlotMark(start + timedelta(days=i), 1, 1, ch == "P") for i, ch in enumerate(pattern)]


def window(slots, i, j):
    return frozenset(m.date for m in slots[i:j + 1])


# ---- validation ----
def test_medical_within_seven_days_of_return_accepted_day_eight_rejected():
    to = date(2026, 7, 16)  # return 07-17, deadline 07-24
    validate_medical(date(2026, 7, 24), date(2026, 7, 14), to, "MC1", FREEZE)
    with pytest.raises(CommandError) as e:
        validate_medical(date(2026, 7, 25), date(2026, 7, 14), to, "MC1", FREEZE)
    assert e.value.code is ErrorCode.LATE_MED


def test_medical_requires_certificate():
    with pytest.raises(CommandError) as e:
        validate_medical(date(2026, 7, 20), date(2026, 7, 14), date(2026, 7, 16), "", FREEZE)
    assert e.value.code is ErrorCode.NO_CERT


def test_medical_after_freeze_rejected_on_freeze_date_allowed():
    validate_medical(FREEZE, date(2026, 10, 30), date(2026, 11, 1), "MC", FREEZE)
    with pytest.raises(CommandError) as e:
        validate_medical(FREEZE + timedelta(days=1), date(2026, 10, 30), date(2026, 11, 1), "MC", FREEZE)
    assert e.value.code is ErrorCode.FREEZE


def test_medical_to_before_from_is_bad_command():
    with pytest.raises(CommandError) as e:
        validate_medical(date(2026, 7, 20), date(2026, 7, 16), date(2026, 7, 14), "MC", FREEZE)
    assert e.value.code is ErrorCode.BAD_CMD


# ---- removal rule ----
def test_example_b_fractional_cap_is_floored():
    # conducted 50, attended 33, 8 medical absent periods: cap floor(7.5)=7 -> 33/43 = 76.74
    sl = marks("P" * 33 + "A" * 17)
    adj = Adjustments(medical_dates=window(sl, 33, 40))  # 8 absent days in window
    c, a = adjusted_counts(sl, adj)
    assert (c, a) == (43, 33) and pct(a, c) == D("76.74")


def test_example_c_medical_lifts_course_out_of_condonation_band():
    # 29/40 = 72.50 condonable; 4 medical absent periods (cap 6) -> 29/36 = 80.56
    sl = marks("P" * 29 + "A" * 11)
    c, a = adjusted_counts(sl, Adjustments(medical_dates=window(sl, 29, 32)))
    assert (c, a) == (36, 29) and pct(a, c) == D("80.56")


def test_cap_stops_removal_at_fifteen_percent():
    sl = marks("P" * 20 + "A" * 20)               # conducted 40 -> cap 6
    removed = br04_medical_removal(sl, window(sl, 20, 39))  # 20 absent candidates
    assert len(removed) == 6


def test_absent_periods_are_removed_before_present_ones():
    sl = marks("PPAAPP")                            # cap floor(.15*6)=0 -> need bigger
    sl = marks("P" * 18 + "AA")                     # conducted 20 -> cap 3
    # window covers 2 present + 2 absent; absents go first, then 1 present
    removed = br04_medical_removal(sl, window(sl, 16, 19))
    assert {sl[i].attended for i in removed} == {False, True}
    assert all(i in removed for i in (18, 19))      # both absent slots removed
    assert len(removed) == 3


def test_fewer_candidates_than_cap_removes_only_candidates():
    sl = marks("P" * 8 + "A" * 2)
    assert len(br04_medical_removal(sl, window(sl, 8, 8))) == 1


def test_no_medical_dates_changes_nothing():
    sl = marks("PPAA")
    assert adjusted_counts(sl, Adjustments()) == (4, 2)


def test_removal_is_by_periods_lab_weight():
    sl = [SlotMark(D0 + timedelta(days=i), 1, 1, True) for i in range(18)]
    lab = SlotMark(D0 + timedelta(days=18), 1, 2, False)   # absent 2-period lab, conducted 20 -> cap 3
    sl.append(lab)
    c, a = adjusted_counts(sl, Adjustments(medical_dates=frozenset({lab.date})))
    assert (c, a) == (18, 18)


# ---- through the runner ----
MONDAYS = [D0 + timedelta(weeks=i) for i in range(20)]


def ds_20(extra_cal=(), pattern="P" * 14 + "A" * 6):
    return make_ds(attendance=[rec(d, 1, "C1", "S1", S.PRESENT if ch == "P" else S.ABSENT)
                               for d, ch in zip(MONDAYS, pattern)], calendar=extra_cal)


def report(r, asof="2026-11-30"):
    return r.reports[date.fromisoformat(asof)]["S1"].course_results[0]


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def test_runner_medical_changes_percentage_and_is_logged_if_late():
    ds = ds_20()
    base = run(ds, "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30")
    assert report(base).pct == D("70.00")                              # 14/20
    med_from = MONDAYS[14]
    to = MONDAYS[16]
    ok = run(ds, f"{to + timedelta(days=1)} | APPLY_MEDICAL | student=S1 from={med_from} to={to} cert=MC1",
             "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30")
    assert (report(ok).conducted, report(ok).attended) == (17, 14)     # cap 3, 3 absent Mondays removed
    assert ok.result.rejections == []
    early_to = MONDAYS[4]  # filed well before the freeze, but 30 days after return -> late, not frozen
    late = run(ds, f"{early_to + timedelta(days=30)} | APPLY_MEDICAL | student=S1 from={MONDAYS[2]} to={early_to} cert=MC1")
    assert late.result.rejections[0].split(" | ")[1] == "E-LATE-MED"


def test_runner_medical_filed_after_asof_does_not_affect_earlier_report():
    ds = ds_20()
    to = MONDAYS[16]
    r = run(ds, f"{to + timedelta(days=2)} | APPLY_MEDICAL | student=S1 from={MONDAYS[14]} to={to} cert=MC1",
            f"{to + timedelta(days=1)} | REPORT_ELIGIBILITY | student=S1 asof={to + timedelta(days=1)}")
    assert report(r, str(to + timedelta(days=1))).conducted == 17      # slots up to `to`, nothing removed


def test_medical_window_over_holiday_removes_nothing_extra():
    hol = MONDAYS[15]
    ds = ds_20(extra_cal=[holiday(hol)])  # that Monday is not conducted at all
    r = run(ds, f"{MONDAYS[17]} | APPLY_MEDICAL | student=S1 from={MONDAYS[14]} to={MONDAYS[16]} cert=MC1",
            "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30")
    assert r.result.rejections == []
    c = report(r)
    assert c.conducted == 19 - 2   # holiday slot absent from conducted; cap floor(.15*19)=2 removed


def test_medical_over_working_saturday_removes_that_slot():
    sat = date(2026, 7, 11)
    ds = make_ds(attendance=[rec(D0, 1, "C1", "S1", S.PRESENT)] * 1 +
                 [rec(sat, 1, "C1", "S1", S.ABSENT)] +
                 [rec(MONDAYS[i], 1, "C1", "S1") for i in range(1, 7)],
                 calendar=[working_saturday(sat, MON)])
    # conducted = 8 -> cap floor(1.2)=1 -> the absent Saturday slot is removed
    r = run(ds, "2026-07-19 | APPLY_MEDICAL | student=S1 from=2026-07-11 to=2026-07-11 cert=MC1",
            "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30")
    assert r.result.rejections == []
    assert (report(r).conducted, report(r).attended) == (7, 7)


def test_runner_medical_unknown_student_and_bad_date():
    r = run(ds_20(),
            "2026-07-20 | APPLY_MEDICAL | student=NOPE from=2026-07-14 to=2026-07-16 cert=MC",
            "2026-07-20 | APPLY_MEDICAL | student=S1 from=oops to=2026-07-16 cert=MC",
            "2026-07-20 | APPLY_MEDICAL | student=S1 from=2026-07-14 to=2026-07-16")
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-NO-STUDENT", "E-BAD-CMD", "E-NO-CERT"]

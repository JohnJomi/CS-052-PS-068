"""BR-06 bereavement: validation (length, filing window, once, freeze) and credit placement."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from builders import days, make_ds, marks, rec, student
from attendance_engine.domain.enums import AttendanceStatus as S
from attendance_engine.domain.errors import CommandError, ErrorCode
from attendance_engine.eligibility.percent import pct
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.leave.adjust import Adjustments, adjusted_counts
from attendance_engine.leave.validators import validate_bereavement
from attendance_engine.runner import Runner

FRM = date(2026, 8, 3)
FREEZE = date(2026, 11, 3)


def v(filed=FRM, n=3, used=False):
    validate_bereavement(filed, FRM, n, FREEZE, used)


def code(**kw):
    with pytest.raises(CommandError) as e:
        v(**kw)
    return e.value.code


# ---- validation ----
@pytest.mark.parametrize("n", [1, 5])
def test_length_boundaries_accepted(n):
    v(n=n)


@pytest.mark.parametrize("n", [0, 6, -1])
def test_length_out_of_range_is_e_brv_len(n):
    assert code(n=n) is ErrorCode.BRV_LEN


def test_filed_on_day_three_accepted_day_four_rejected():
    v(filed=FRM + timedelta(days=3))
    assert code(filed=FRM + timedelta(days=4)) is ErrorCode.LATE_BRV


def test_filed_before_the_first_day_is_fine():
    v(filed=FRM - timedelta(days=1))


def test_second_bereavement_is_e_brv_once():
    assert code(used=True) is ErrorCode.BRV_ONCE


def test_bereavement_after_freeze_rejected():
    assert code(filed=FREEZE + timedelta(days=1)) is ErrorCode.FREEZE


# ---- credit ----
def test_bereavement_credits_absent_slots_without_the_duty_cap():
    sl = marks("P" * 10 + "A" * 5)                     # duty cap would be floor(10% of 15)=1
    c, a = adjusted_counts(sl, Adjustments(bereavement_dates=days(sl, 10, 14)))
    assert (c, a) == (15, 15)


def test_bereavement_does_not_consume_the_duty_cap():
    sl = marks("P" * 10 + "AAAAA" + "AAA")             # conducted 18 -> duty cap 1
    adj = Adjustments(bereavement_dates=days(sl, 10, 14), duty_days=days(sl, 15, 17))
    assert adjusted_counts(sl, adj) == (18, 16)         # 10 + 5 bereavement + 1 duty


def test_present_slots_on_bereavement_days_are_untouched():
    sl = marks("PPPP")
    assert adjusted_counts(sl, Adjustments(bereavement_dates=days(sl, 0, 3))) == (4, 4)


def test_medical_removed_slot_is_not_credited_twice():
    sl = marks("P" * 17 + "AAA")                       # medical cap 3 removes all three
    both = days(sl, 17, 19)
    assert adjusted_counts(sl, Adjustments(medical_dates=both, bereavement_dates=both)) == (17, 17)


# ---- through the runner ----
MONDAYS = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(20)]


def build():
    pattern = "P" * 14 + "A" * 6
    return make_ds(attendance=[rec(d, 1, "C1", "S1", S.PRESENT if ch == "P" else S.ABSENT)
                               for d, ch in zip(MONDAYS, pattern)])


def run(*lines):
    r = Runner(build())
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


REPORT = "2026-11-30 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-30"


def cr(r):
    return r.reports[date(2026, 11, 30)]["S1"].course_results[0]


def test_runner_bereavement_credits_the_covered_days():
    start = MONDAYS[14]                                  # covers Mon 14 .. Fri: only that Monday has a slot
    r = run(f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=5", REPORT)
    assert r.result.rejections == []
    assert (cr(r).conducted, cr(r).attended) == (20, 15)


def test_runner_second_bereavement_and_late_and_long_are_rejected():
    start = MONDAYS[14]
    r = run(f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=2",
            f"{start} | APPLY_BEREAVEMENT | student=S1 from={MONDAYS[15]} days=2",
            f"{MONDAYS[16] + timedelta(days=4)} | APPLY_BEREAVEMENT | student=S1 from={MONDAYS[16]} days=2",
            f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=6",
            f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=x",
            f"{start} | APPLY_BEREAVEMENT | student=NOPE from={start} days=2")
    assert [x.split(" | ")[1] for x in r.result.rejections] == [
        "E-BRV-ONCE", "E-LATE-BRV", "E-BRV-LEN", "E-BAD-CMD", "E-NO-STUDENT"]


def test_runner_rejected_bereavement_does_not_use_up_the_semester_allowance():
    start = MONDAYS[14]
    r = run(f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=9",   # rejected: too long
            f"{start} | APPLY_BEREAVEMENT | student=S1 from={start} days=2",   # still allowed
            REPORT)
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-BRV-LEN"]
    assert cr(r).attended == 15


def test_runner_bereavement_filed_after_asof_is_not_applied():
    start = MONDAYS[14]
    r = run(f"{start + timedelta(days=1)} | APPLY_BEREAVEMENT | student=S1 from={start} days=1",
            f"{start} | REPORT_ELIGIBILITY | student=S1 asof={start}")
    assert (r.reports[start]["S1"].course_results[0].attended) == 14

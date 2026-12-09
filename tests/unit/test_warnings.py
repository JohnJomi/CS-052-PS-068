"""BR-10 monthly warnings: thresholds, once-per-level, replay independence, letters."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from builders import make_ds, rec, slot, student, MON
from attendance_engine.discipline import cutoff_dates, replay_warnings
from attendance_engine.domain.enums import AttendanceStatus as S, WarningLevel as W
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.ingest.letters import letter_filename, render_letter
from attendance_engine.main import main
from attendance_engine.runner import Runner

C = [date(2026, 7, 31), date(2026, 8, 31), date(2026, 9, 30), date(2026, 10, 31)]


def levels(*pcts, start=0):
    ev = replay_warnings("S1", [(C[start + i], None if p is None else D(p)) for i, p in enumerate(pcts)])
    return [(e.level, e.cutoff_date) for e in ev]


# ---- thresholds ----
@pytest.mark.parametrize("pct,expected", [("80.00", []), ("79.99", [W.W1]), ("75.00", [W.W1]),
                                          ("74.99", [W.W2]), ("0.00", [W.W2]), ("100.00", [])])
def test_threshold_boundaries(pct, expected):
    assert [lv for lv, _ in levels(pct)] == expected


# ---- once per level ----
def test_each_level_is_issued_once_per_semester():
    assert levels("79", "78", "77") == [(W.W1, C[0])]


def test_w1_then_w2_then_parent_meeting_on_third_low_month():
    # 79 (W1), then 74, 73, 72 are three cut-offs below 75: W2 at the first, parent meeting at the third
    assert levels("79", "74", "73", "72") == [(W.W1, C[0]), (W.W2, C[1]), (W.PARENT_MEETING, C[3])]


def test_two_low_months_are_not_enough_for_a_parent_meeting():
    assert levels("79", "74", "73") == [(W.W1, C[0]), (W.W2, C[1])]


def test_first_cutoff_below_75_issues_only_w2_and_w1_is_never_issued_later():  # Q-16
    assert levels("70", "78") == [(W.W2, C[0])]


def test_third_month_below_75_is_cumulative_not_consecutive():  # Q-07
    assert levels("70", "80", "70", "70") == [(W.W2, C[0]), (W.PARENT_MEETING, C[3])]


def test_recovery_between_does_not_reissue_w2():
    assert levels("70", "90", "70") == [(W.W2, C[0])]


def test_cutoffs_with_no_data_are_skipped_and_not_counted():
    assert levels(None, "70", None, "70") == [(W.W2, C[1])]


def test_input_order_does_not_matter():
    shuffled = replay_warnings("S1", [(C[3], D("72")), (C[0], D("79")), (C[2], D("73")), (C[1], D("74"))])
    assert [(e.level, e.cutoff_date) for e in shuffled] == [(W.W1, C[0]), (W.W2, C[1]), (W.PARENT_MEETING, C[3])]


# ---- cutoff dates ----
def test_cutoffs_are_month_ends_capped_at_semester_end():
    assert cutoff_dates(date(2026, 7, 1), date(2026, 11, 20), (2026, 10)) == C
    assert cutoff_dates(date(2026, 7, 1), date(2026, 11, 20), (2026, 11))[-1] == date(2026, 11, 20)


@pytest.mark.parametrize("month", [(2026, 6), (2026, 12), (2027, 1)])
def test_months_outside_semester_have_no_cutoffs(month):
    assert cutoff_dates(date(2026, 7, 1), date(2026, 11, 20), month) == []


# ---- runner: replay independence and letters ----
MONDAYS = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(16)]


def build(pattern):
    """S1 attendance by Monday; one course. Pattern chars align with MONDAYS."""
    return make_ds(students=[student("S1")],
                   attendance=[rec(d, 1, "C1", "S1", S.PRESENT if ch == "P" else S.ABSENT)
                               for d, ch in zip(MONDAYS, pattern)])


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


#  Jul(4 Mondays)  Aug(5)    Sep(4)  Oct(3 up to 10-26 -> 16 total)
PATTERN = "PPPP" + "AAAPP" + "AAAA" + "AAA"


def test_run_warnings_for_october_alone_equals_running_jul_to_oct_in_sequence():
    ds = build(PATTERN)
    alone = run(ds, "2026-10-31 | RUN_WARNINGS | month=2026-10").result.letters
    seq = run(ds, *[f"2026-10-31 | RUN_WARNINGS | month=2026-{m:02d}" for m in (7, 8, 9, 10)])
    assert list(alone) == ["S1_3_2026-10-31.txt"]                # October's only new event
    assert {k: v for k, v in seq.result.letters.items() if "2026-10-31" in k} == alone
    assert set(seq.result.letters) == {"S1_2_2026-08-31.txt", "S1_3_2026-10-31.txt"}


def test_each_level_is_issued_at_the_cutoff_where_it_first_applies():
    # Jul 100% | Aug 6/9=66.67 (first <75: W2) | Sep 6/13 (2nd low) | Oct 6/16 (3rd low: parent meeting)
    ds = build(PATTERN)
    r = run(ds, *[f"2026-10-31 | RUN_WARNINGS | month=2026-{m:02d}" for m in (7, 8, 9, 10)])
    assert sorted(r.result.letters) == ["S1_2_2026-08-31.txt", "S1_3_2026-10-31.txt"]


def test_letters_content_level_two_copies_parent():
    s = student("S1")
    from attendance_engine.domain.models import WarningEvent
    w2 = WarningEvent("S1", W.W2, date(2026, 9, 30), D("72.50"))
    text = render_letter(s, w2)
    assert "CC: S1@example.com" in text and "72.50%" in text
    assert letter_filename(w2) == "S1_2_2026-09-30.txt"
    assert "CC:" not in render_letter(s, WarningEvent("S1", W.W1, date(2026, 9, 30), D("78.00")))
    pm = render_letter(s, WarningEvent("S1", W.PARENT_MEETING, date(2026, 10, 31), D("60.00")))
    assert pm.startswith("To: S1@example.com") and "Parent meeting" in pm


def test_run_warnings_bad_month_is_bad_command_not_crash():
    r = run(build(PATTERN), "2026-10-31 | RUN_WARNINGS | month=oct", "2026-10-31 | RUN_WARNINGS | month=2027-03",
            "2026-10-31 | RUN_WARNINGS | month=2026-13")
    assert [x.split(" | ")[1] for x in r.result.rejections] == ["E-BAD-CMD"] * 3


def test_warnings_respect_leave_applied_before_the_run():
    # Jul/Aug all present; Sep all absent: 9/13 = 69.23 -> W2 at the Sep cut-off.
    ds = build("PPPP" + "PPPPP" + "AAAA" + "AAA")
    base = run(ds, "2026-10-31 | RUN_WARNINGS | month=2026-09").result.letters
    assert list(base) == ["S1_2_2026-09-30.txt"]
    # One bereavement day on Sep 7 credits that absence: 10/13 = 76.92 -> only level 1.
    sep7 = MONDAYS[9]
    assert sep7 == date(2026, 9, 7)
    brv = run(ds, f"{sep7} | APPLY_BEREAVEMENT | student=S1 from={sep7} days=1",
              "2026-10-31 | RUN_WARNINGS | month=2026-09")
    assert brv.result.rejections == [] and list(brv.result.letters) == ["S1_1_2026-09-30.txt"]


def test_cli_writes_letter_files(tmp_path):
    from pathlib import Path
    fix = Path(__file__).resolve().parents[1] / "fixtures"
    assert main(["--data", str(fix / "data"), "--commands", str(fix / "commands.txt"), "--out", str(tmp_path)]) == 0
    files = sorted(p.name for p in (tmp_path / "letters").glob("*.txt"))
    assert files and all(n.endswith("_2026-10-31.txt") for n in files)

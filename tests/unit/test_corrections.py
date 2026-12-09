"""BR-12 freeze, CORRECT vs PRINCIPAL_CORRECT, audit log, correction overlay semantics."""
from datetime import date, timedelta
from pathlib import Path

from builders import make_ds, od, rec, student
from attendance_engine.domain.enums import AttendanceStatus as S, ODType
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.main import main
from attendance_engine.runner import Runner

D0 = date(2026, 7, 6)
MONDAYS = [D0 + timedelta(weeks=i) for i in range(10)]
FREEZE = date(2026, 11, 3)
FIX = Path(__file__).resolve().parents[1] / "fixtures"


def build(pattern="PPPPPPPPAA", **kw):
    return make_ds(attendance=[rec(d, 1, "C1", "S1", S.PRESENT if ch == "P" else S.ABSENT)
                               for d, ch in zip(MONDAYS, pattern)], **kw)


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def codes(r):
    return [x.split(" | ")[1] for x in r.result.rejections]


def fix(d, status, filed="2026-09-20", name="CORRECT", reason="scan_error", period=1, sid="S1", course="C1"):
    return (f"{filed} | {name} | student={sid} date={d} period={period} course={course} "
            f"status={status} reason={reason}")


def report(r, asof="2026-10-31"):
    cr = r.reports[date.fromisoformat(asof)]["S1"].course_results[0]
    return cr.conducted, cr.attended


REPORT = "2026-10-31 | REPORT_ELIGIBILITY | student=S1 asof=2026-10-31"


# ---- effect ----
def test_correction_flips_absent_to_present():
    r = run(build(), fix(MONDAYS[8], "P"), REPORT)
    assert codes(r) == [] and report(r) == (10, 9)


def test_correction_flips_present_to_absent():
    r = run(build(), fix(MONDAYS[0], "A"), REPORT)
    assert report(r) == (10, 7)


def test_later_correction_overrides_earlier_one():
    r = run(build(), fix(MONDAYS[8], "P", filed="2026-09-20"), fix(MONDAYS[8], "A", filed="2026-09-21"), REPORT)
    assert report(r) == (10, 8)


def test_correction_is_not_visible_to_reports_before_it_was_filed():
    r = run(build(), fix(MONDAYS[8], "P", filed="2026-10-20"),
            "2026-10-15 | REPORT_ELIGIBILITY | student=S1 asof=2026-10-15")
    assert report(r, "2026-10-15") == (10, 8)      # before the filing date: unchanged


def test_attendance_rows_are_never_mutated():
    ds = build()
    before = ds.attendance
    run(ds, fix(MONDAYS[8], "P"))
    assert ds.attendance == before


def test_correction_can_mark_a_slot_nobody_was_marked_for():
    ds = build("PPPPPPPPAA")
    extra = D0 + timedelta(weeks=12)                # a Monday with no records at all
    r = run(ds, fix(extra, "P"), "2026-11-02 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-02")
    assert codes(r) == [] and report(r, "2026-11-02") == (11, 9)


def test_corrected_late_counts_as_within_grace():   # D-19
    r = run(build(), fix(MONDAYS[8], "L"), REPORT)
    assert report(r) == (10, 9)


def test_corrected_od_needs_an_approval_for_that_date():
    r = run(build(), fix(MONDAYS[8], "OD"), REPORT)
    assert report(r) == (10, 8)
    ds = build(od_approvals=[od("S1", MONDAYS[8], ODType.OTHER)])
    assert report(run(ds, fix(MONDAYS[8], "OD"), REPORT)) == (10, 9)


# ---- BR-12 ----
def test_correct_on_freeze_date_accepted_next_day_needs_principal():
    on = run(build(), fix(MONDAYS[8], "P", filed=str(FREEZE)))
    after = run(build(), fix(MONDAYS[8], "P", filed=str(FREEZE + timedelta(days=1))))
    assert codes(on) == [] and codes(after) == ["E-PRINCIPAL-REQ"]


def test_rejected_correction_changes_nothing_and_is_not_audited():
    r = run(build(), fix(MONDAYS[8], "P", filed="2026-11-05"),
            "2026-11-05 | REPORT_ELIGIBILITY | student=S1 asof=2026-10-31")
    assert report(r) == (10, 8) and r.result.audit == []


def test_principal_correct_after_freeze_is_accepted_and_audited():
    r = run(build(), fix(MONDAYS[8], "P", filed="2026-11-05", name="PRINCIPAL_CORRECT", reason="medical_board"),
            "2026-11-06 | REPORT_ELIGIBILITY | student=S1 asof=2026-11-06")
    assert codes(r) == [] and report(r, "2026-11-06") == (10, 9)
    assert len(r.result.audit) == 1
    line = r.result.audit[0]
    assert "PRINCIPAL" in line and "A->P" in line and "reason=medical_board" in line and "2026-11-05" in line


def test_faculty_correction_is_audited_too_with_old_and_new_status():
    r = run(build(), fix(MONDAYS[0], "A"))
    assert "FACULTY" in r.result.audit[0] and "P->A" in r.result.audit[0]


def test_audit_old_status_of_unmarked_slot_is_unmarked():
    r = run(build(), fix(D0 + timedelta(weeks=12), "P"))
    assert "UNMARKED->P" in r.result.audit[0]


# ---- bad input ----
def test_correction_rejections():
    r = run(build(),
            fix(MONDAYS[8], "P", sid="NOPE"),
            fix(MONDAYS[8], "P", course="C9"),
            fix(MONDAYS[8], "Z"),
            fix(MONDAYS[8], "P", period="x"),
            fix(MONDAYS[8], "P", period=7),                    # no such period for that course
            fix(D0 + timedelta(days=1), "P"),                  # a Tuesday: course has no slot
            fix("not-a-date", "P"))
    assert codes(r) == ["E-NO-STUDENT", "E-NO-COURSE", "E-BAD-CMD", "E-BAD-CMD", "E-BAD-CMD", "E-BAD-CMD", "E-BAD-CMD"]
    assert r.result.audit == []


def test_condonation_validation_sees_corrections():
    """A correction that lifts a course into the condonable band makes APPLY_CONDONATION valid."""
    ds = build("PPPPPPAAAA")                                  # 60% -> detained, not condonable
    one = run(ds, fix(MONDAYS[6], "P", filed="2026-09-20"),
              "2026-09-21 | APPLY_CONDONATION | student=S1 course=C1")
    assert codes(one) == []                                    # 7/10 = 70.00 -> band 1, accepted
    two = run(ds, fix(MONDAYS[6], "P", filed="2026-09-20"), fix(MONDAYS[7], "P", filed="2026-09-20"),
              "2026-09-21 | APPLY_CONDONATION | student=S1 course=C1")
    assert codes(two) == ["E-NOT-CONDONABLE"]                  # 8/10 = 80.00 -> already eligible


# ---- CLI writes the audit log ----
def test_cli_writes_audit_log(tmp_path):
    cmds = tmp_path / "c.txt"
    cmds.write_text("2026-09-20 | CORRECT | student=S001 date=2026-07-06 period=1 course=CS301 status=A reason=typo\n")
    assert main(["--data", str(FIX / "data"), "--commands", str(cmds), "--out", str(tmp_path / "o")]) == 0
    assert "P->A" in (tmp_path / "o" / "audit.log").read_text()

"""Command handling + CLI end to end."""
from datetime import date, timedelta
from pathlib import Path


from builders import make_ds, rec, slot, student
from attendance_engine.domain.enums import Weekday
from attendance_engine.domain.enums import AttendanceStatus as S
from attendance_engine.ingest.command_parser import parse_line
from attendance_engine.main import main
from attendance_engine.runner import Runner

FIX = Path(__file__).resolve().parents[1] / "fixtures"
MONDAYS = [date(2026, 7, 6) + timedelta(weeks=i) for i in range(7)]


def ds_band(n_present=5):
    """Course C1: n_present present of 7 Mondays (5 -> 71.43, condonable band 1)."""
    st = [S.PRESENT] * n_present + [S.ABSENT] * (7 - n_present)
    return make_ds(attendance=[rec(d, 1, "C1", "S1", s) for d, s in zip(MONDAYS, st)])


def run(ds, *lines):
    r = Runner(ds)
    r.run([parse_line(i + 1, l) for i, l in enumerate(lines)])
    return r


def codes(r):
    return [x.split(" | ")[1] for x in r.result.rejections]


def test_condonation_accepted_when_in_band():
    r = run(ds_band(), "2026-08-31 | APPLY_CONDONATION | student=S1 course=C1")
    assert codes(r) == [] and r.condonation_ledger["S1"] == [(date(2026, 8, 31), "C1")]


def test_condonation_rejects_unknown_student_and_course():
    r = run(ds_band(),
            "2026-08-31 | APPLY_CONDONATION | student=NOPE course=C1",
            "2026-08-31 | APPLY_CONDONATION | student=S1 course=C9")
    assert codes(r) == ["E-NO-STUDENT", "E-NO-COURSE"]


def test_condonation_rejects_course_not_in_band():
    r = run(ds_band(7), "2026-08-31 | APPLY_CONDONATION | student=S1 course=C1")      # 100%
    r2 = run(ds_band(2), "2026-08-31 | APPLY_CONDONATION | student=S1 course=C1")     # 28.57%
    assert codes(r) == ["E-NOT-CONDONABLE"] and codes(r2) == ["E-NOT-CONDONABLE"]


def test_freeze_date_itself_is_allowed_next_day_is_rejected():  # BR-12 / Q-09
    on = run(ds_band(), "2026-11-03 | APPLY_CONDONATION | student=S1 course=C1")
    after = run(ds_band(), "2026-11-04 | APPLY_CONDONATION | student=S1 course=C1")
    assert codes(on) == [] and codes(after) == ["E-FREEZE"]


def ds_three_condonable():
    """Courses C1, C2, C3, each 5 of 7 present (71.43, condonable band 1)."""
    courses = ("C1", "C2", "C3")
    tt = [slot(Weekday.MON, 1, "C1"), slot(Weekday.MON, 2, "C2"), slot(Weekday.MON, 3, "C3")]
    att = []
    for n, c in enumerate(courses, start=1):
        for d, s in zip(MONDAYS, [S.PRESENT] * 5 + [S.ABSENT] * 2):
            att.append(rec(d, n, c, "S1", s))
    return make_ds(students=[student("S1")], timetable=tt, attendance=att, courses=courses)


def condone_then_report(*courses):
    return run(ds_three_condonable(),
               *[f"2026-08-31 | APPLY_CONDONATION | student=S1 course={c}" for c in courses],
               "2026-08-31 | REPORT_ELIGIBILITY | student=S1 asof=2026-10-31")


def test_third_condonation_is_rejected_and_course_ends_detained():
    r = condone_then_report("C1", "C2", "C3")
    assert codes(r) == ["E-CONDONE-MAX"]
    snap = r.reports[date(2026, 10, 31)]["S1"]
    assert [x.status.value for x in snap.course_results] == ["CONDONED", "CONDONED", "DETAINED"]
    assert snap.total_fee == 1000  # two accepted condonations, Rs 500 each (Q-10)


def test_repeated_condonation_request_does_not_use_a_second_slot():  # BR-09
    # Re-filing C1 is not a new slot, so C2 is condoned; the log must agree with the report.
    r = condone_then_report("C1", "C1", "C2")
    assert codes(r) == []
    snap = r.reports[date(2026, 10, 31)]["S1"]
    assert [x.status.value for x in snap.course_results] == ["CONDONED", "CONDONED", "SHORT"]


def test_report_unknown_section_and_bad_asof_are_logged_not_crashes():
    r = run(ds_band(),
            "2026-10-31 | REPORT_ELIGIBILITY | section=ZZ asof=2026-10-31",
            "2026-10-31 | REPORT_ELIGIBILITY | section=A asof=not-a-date")
    assert codes(r) == ["E-NO-STUDENT", "E-BAD-CMD"]


def test_unimplemented_commands_are_skipped_not_crashes(monkeypatch):
    import attendance_engine.runner as runner_mod
    monkeypatch.setattr(runner_mod, "IMPLEMENTED", set())      # simulate a command the engine lacks
    r = run(ds_band(), "2026-10-31 | RUN_WARNINGS | month=2026-10")
    assert codes(r) == ["SKIPPED"]


def test_condonation_filed_after_asof_is_not_applied_to_that_report():
    r = run(ds_band(),
            "2026-09-10 | APPLY_CONDONATION | student=S1 course=C1",
            "2026-09-01 | REPORT_ELIGIBILITY | student=S1 asof=2026-09-01")
    assert r.reports[date(2026, 9, 1)]["S1"].course_results[0].status.value == "SHORT"


# ---- CLI ----
def run_cli(out):
    return main(["--data", str(FIX / "data"), "--commands", str(FIX / "commands.txt"), "--out", str(out)])


def test_cli_end_to_end_on_fixtures(tmp_path):
    assert run_cli(tmp_path / "out") == 0
    report = (tmp_path / "out" / "eligibility_2026-10-31.csv").read_text().splitlines()
    assert report[0] == "student_id,course_id,conducted,attended,pct,status,fee,fine"
    assert "S001,OVERALL,4,2,50.00,NOT_ELIGIBLE,0,0" in report
    log = (tmp_path / "out" / "rejections.log").read_text()
    assert "E-NOT-CONDONABLE" in log and "SKIPPED" not in log


def test_cli_output_is_deterministic(tmp_path):
    run_cli(tmp_path / "a"), run_cli(tmp_path / "b")
    for name in ("eligibility_2026-10-31.csv", "rejections.log"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_cli_missing_data_dir_exits_nonzero(tmp_path):
    assert main(["--data", str(tmp_path / "nope"), "--commands", str(FIX / "commands.txt"),
                 "--out", str(tmp_path / "o")]) == 2


def test_cli_bad_command_lines_do_not_stop_the_run(tmp_path):
    cmds = tmp_path / "c.txt"
    cmds.write_text("garbage line\n2026-10-31 | REPORT_ELIGIBILITY | section=A asof=2026-10-31\n")
    assert main(["--data", str(FIX / "data"), "--commands", str(cmds), "--out", str(tmp_path / "o")]) == 0
    assert "E-BAD-CMD" in (tmp_path / "o" / "rejections.log").read_text()
    assert (tmp_path / "o" / "eligibility_2026-10-31.csv").exists()

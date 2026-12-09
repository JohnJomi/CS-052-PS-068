"""Executes a command file against a DataSet and writes outputs (§16).

Every command in architecture §5 is implemented. A recognised command missing from IMPLEMENTED is
logged as SKIPPED so a run never crashes on it (D-10, D-18).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from attendance_engine.counting import Counter
from attendance_engine.domain.errors import CommandError, ErrorCode
from attendance_engine.bonus import (
    flag_biometric, write_biometric_flags, write_periods_needed)
from attendance_engine.discipline import cutoff_dates, replay_warnings
from attendance_engine.domain.enums import AttendanceStatus, ODType
from attendance_engine.domain.models import BereavementApplication, Correction, DutyApplication, MedicalApplication
from attendance_engine.eligibility import compute_snapshot
from attendance_engine.leave import ApplicationLedger, adjusted_counts
from attendance_engine.leave.validators import (
    validate_bereavement, validate_correction, validate_duty, validate_medical)
from attendance_engine.domain.enums import CourseStatus
from attendance_engine.eligibility.course_status import br09_classify
from attendance_engine.eligibility.percent import pct
from attendance_engine.ingest.command_parser import ParsedCommand, parse_commands
from attendance_engine.ingest.letters import letter_filename, render_letter
from attendance_engine.ingest.loaders import load_all
from attendance_engine.reports import write_eligibility, write_register, write_shortage

IMPLEMENTED = {"APPLY_CONDONATION", "REPORT_ELIGIBILITY", "APPLY_MEDICAL", "APPLY_DUTY", "APPLY_BEREAVEMENT",
               "CORRECT", "PRINCIPAL_CORRECT", "RUN_WARNINGS",
               "REPORT_REGISTER", "REPORT_SHORTAGE",
               "PERIODS_NEEDED", "FLAG_BIOMETRIC"}


@dataclass
class RunResult:
    rejections: list[str] = field(default_factory=list)
    outputs: list[Path] = field(default_factory=list)
    audit: list[str] = field(default_factory=list)
    letters: dict[str, str] = field(default_factory=dict)   # filename -> text


class Runner:
    def __init__(self, ds, asof_override: Optional[date] = None):
        self.ds = ds
        self.counter = Counter(ds)
        self.asof_override = asof_override
        self.students = {s.student_id: s for s in ds.students}
        self.courses = {c.course_id for c in ds.courses}
        self.enrolled = {(e.student_id, e.course_id) for e in ds.enrollments}
        # student_id -> [(filed_date, course_id)] in command order (D-06: ledger, not mutation)
        self.ledger = ApplicationLedger()
        self.condonation_ledger: dict[str, list[tuple[date, str]]] = {}
        self.reports: dict[date, dict[str, object]] = {}
        self.registers: dict[tuple[str, date], list] = {}   # (section, asof) -> snapshots
        self.shortages: dict[date, dict[str, object]] = {}
        self.needed: dict[date, dict[str, object]] = {}
        self.biometric_flags: dict[date, list] = {}
        self.result = RunResult()

    # ---- helpers ----
    def _reject(self, cmd: ParsedCommand, err: CommandError) -> None:
        self.result.rejections.append(f"line {cmd.line_no} | {err.code.value} | {err.message} | {cmd.raw}")

    def _requests(self, student_id: str, as_of: date) -> list[str]:
        return [c for filed, c in self.condonation_ledger.get(student_id, []) if filed <= as_of]

    # ---- commands ----
    def apply_condonation(self, cmd: ParsedCommand) -> None:
        sid, cid = cmd.args["student"], cmd.args["course"]
        student = self.students.get(sid)
        if student is None:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        if cid not in self.courses or (sid, cid) not in self.enrolled:
            raise CommandError(ErrorCode.NO_COURSE, f"{cid} (unknown or not enrolled for {sid})")
        if cmd.filed_date > self.counter.cal.freeze_date():  # BR-12: freeze date itself is allowed (Q-09)
            raise CommandError(ErrorCode.FREEZE, f"filed {cmd.filed_date}")
        conducted, attended = adjusted_counts(
            self.counter.course_slots(student, cid, cmd.filed_date), self.ledger.adjustments(sid, cmd.filed_date))
        status, _ = br09_classify(pct(attended, conducted))
        if status is not CourseStatus.CONDONABLE:
            raise CommandError(ErrorCode.NOT_CONDONABLE, f"{cid} is {status.value}")
        self.condonation_ledger.setdefault(sid, []).append((cmd.filed_date, cid))
        # Same BR-09 slot assignment the reports use, so the log can never disagree with them.
        # Kept in the ledger: the snapshot turns a course past the limit into DETAINED (Example D, D-17).
        snap = self._snapshot(student, cmd.filed_date)
        if any(r.course_id == cid and r.status is CourseStatus.DETAINED for r in snap.course_results):
            raise CommandError(ErrorCode.CONDONE_MAX, f"{cid}: slots exhausted for {sid}")

    def apply_medical(self, cmd: ParsedCommand) -> None:
        sid = cmd.args["student"]
        if sid not in self.students:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        frm, to = _parse_date(cmd.args["from"]), _parse_date(cmd.args["to"])
        cert = cmd.args.get("cert", "")
        validate_medical(cmd.filed_date, frm, to, cert, self.counter.cal.freeze_date())
        self.ledger.add(MedicalApplication, sid, cmd.filed_date, from_date=frm, to_date=to, cert_ref=cert)

    def apply_duty(self, cmd: ParsedCommand) -> None:
        sid = cmd.args["student"]
        student = self.students.get(sid)
        if student is None:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        try:
            otype = ODType(cmd.args["type"].upper())
        except ValueError:
            raise CommandError(ErrorCode.BAD_CMD, f"unknown duty type {cmd.args['type']!r}")
        d = _parse_date(cmd.args["date"])
        approved = {a.type for a in self.ds.od_approvals if a.student_id == sid and a.date == d and a.approved}
        drives = {p.date for p in self.ds.placement_drives}
        validate_duty(cmd.filed_date, self.counter.cal.freeze_date(), otype, d, approved,
                      student.is_final_year, drives, self.ledger.duty_pool_days(sid))
        self.ledger.add(DutyApplication, sid, cmd.filed_date, type=otype, date=d)

    def apply_bereavement(self, cmd: ParsedCommand) -> None:
        sid = cmd.args["student"]
        if sid not in self.students:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        frm = _parse_date(cmd.args["from"])
        try:
            n = int(cmd.args["days"])
        except ValueError:
            raise CommandError(ErrorCode.BAD_CMD, f"days must be an integer, got {cmd.args['days']!r}")
        used = bool(self.ledger.accepted(BereavementApplication, sid, date.max))
        validate_bereavement(cmd.filed_date, frm, n, self.counter.cal.freeze_date(), used)
        self.ledger.add(BereavementApplication, sid, cmd.filed_date, from_date=frm, days=n)

    def _correct(self, cmd: ParsedCommand, by_principal: bool) -> None:
        a = cmd.args
        sid, cid = a["student"], a["course"]
        student = self.students.get(sid)
        if student is None:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        if cid not in self.courses or (sid, cid) not in self.enrolled:
            raise CommandError(ErrorCode.NO_COURSE, f"{cid} (unknown or not enrolled for {sid})")
        try:
            status = AttendanceStatus(a["status"].upper())
            period = int(a["period"])
        except ValueError:
            raise CommandError(ErrorCode.BAD_CMD, f"bad status/period {a['status']!r}/{a['period']!r}")
        d = _parse_date(a["date"])
        if not any(s.period_no == period and s.course_id == cid
                   for s in self.counter.cal.timetable_for(d, student.section)):
            raise CommandError(ErrorCode.BAD_CMD, f"{cid} has no period {period} on {d} for section {student.section}")
        validate_correction(cmd.filed_date, self.counter.cal.freeze_date(), by_principal)
        old = self.counter.effective_record(sid, d, period, cid, cmd.filed_date)
        self.counter.add_correction(Correction(sid, d, period, cid, status, a["reason"], by_principal, cmd.filed_date))
        self.result.audit.append(
            f"line {cmd.line_no} | {'PRINCIPAL' if by_principal else 'FACULTY'} | logged {cmd.filed_date} | "
            f"{sid} {d} P{period} {cid} {old.status.value if old else 'UNMARKED'}->{status.value} | reason={a['reason']}")

    def correct(self, cmd: ParsedCommand) -> None:
        self._correct(cmd, by_principal=False)

    def principal_correct(self, cmd: ParsedCommand) -> None:
        self._correct(cmd, by_principal=True)

    def run_warnings(self, cmd: ParsedCommand) -> None:
        month = cmd.args["month"]
        try:
            y, m = (int(x) for x in month.split("-"))
            date(y, m, 1)
        except ValueError:
            raise CommandError(ErrorCode.BAD_CMD, f"month must be YYYY-MM, got {month!r}")
        sem = self.counter.cal.semester
        cutoffs = cutoff_dates(sem.start, sem.end, (y, m))
        if not cutoffs:
            raise CommandError(ErrorCode.BAD_CMD, f"month {month} is outside the semester")
        for s in sorted(self.ds.students, key=lambda x: x.student_id):
            overalls = [(c, compute_snapshot(self.counter, s, c, self._requests(s.student_id, c),
                                             self.ledger.adjustments(s.student_id, c)).overall_pct)
                        for c in cutoffs]
            for ev in replay_warnings(s.student_id, overalls):
                if ev.cutoff_date == cutoffs[-1]:               # only this month's new warnings
                    self.result.letters[letter_filename(ev)] = render_letter(s, ev)

    def _section_snapshots(self, cmd: ParsedCommand, as_of: date) -> list:
        sec = cmd.args["section"]
        targets = [s for s in self.ds.students if s.section == sec]
        if not targets:
            raise CommandError(ErrorCode.NO_STUDENT, f"no students in section {sec}")
        return [self._snapshot(s, as_of) for s in targets]

    def _snapshot(self, student, as_of: date):
        return compute_snapshot(self.counter, student, as_of, self._requests(student.student_id, as_of),
                                self.ledger.adjustments(student.student_id, as_of))

    def _asof(self, cmd: ParsedCommand) -> date:
        return self.asof_override or _parse_date(cmd.args["asof"])

    def report_eligibility(self, cmd: ParsedCommand) -> None:
        as_of = self._asof(cmd)
        if "student" in cmd.args:
            sid = cmd.args["student"]
            if sid not in self.students:
                raise CommandError(ErrorCode.NO_STUDENT, sid)
            snaps = [self._snapshot(self.students[sid], as_of)]
        else:
            snaps = self._section_snapshots(cmd, as_of)
        bucket = self.reports.setdefault(as_of, {})
        for snap in snaps:
            bucket[snap.student_id] = snap

    def report_register(self, cmd: ParsedCommand) -> None:
        as_of = self._asof(cmd)
        self.registers[(cmd.args["section"], as_of)] = self._section_snapshots(cmd, as_of)

    def report_shortage(self, cmd: ParsedCommand) -> None:
        as_of = self._asof(cmd)
        snaps = self._section_snapshots(cmd, as_of)          # validate first: a rejected command writes nothing
        bucket = self.shortages.setdefault(as_of, {})
        for snap in snaps:
            bucket[snap.student_id] = snap

    def periods_needed(self, cmd: ParsedCommand) -> None:
        as_of = self._asof(cmd)
        sid = cmd.args["student"]
        if sid not in self.students:
            raise CommandError(ErrorCode.NO_STUDENT, sid)
        self.needed.setdefault(as_of, {})[sid] = self._snapshot(self.students[sid], as_of)

    def flag_biometric(self, cmd: ParsedCommand) -> None:
        as_of = self._asof(cmd)
        self.biometric_flags[as_of] = flag_biometric(self.counter, as_of)

    # ---- driver ----
    def run(self, commands: list[ParsedCommand]) -> None:
        for cmd in commands:
            if cmd.name not in IMPLEMENTED:
                self.result.rejections.append(
                    f"line {cmd.line_no} | SKIPPED | {cmd.name} not implemented yet | {cmd.raw}")
                continue
            try:
                getattr(self, cmd.name.lower())(cmd)
            except CommandError as e:
                self._reject(cmd, e)
            except ValueError as e:  # e.g. malformed asof date: bad command, never a crash
                self._reject(cmd, CommandError(ErrorCode.BAD_CMD, str(e)))


def _parse_date(v: str) -> date:
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError(f"invalid date {v!r}")


def run_all(data_dir, commands_path, out_dir, asof: Optional[date] = None) -> RunResult:
    ds = load_all(data_dir)  # InputFileError propagates -> CLI exits non-zero
    commands, parse_errors = parse_commands(commands_path)
    runner = Runner(ds, asof)
    # Parse errors and commands are merged back into file order for the log.
    runner.run(commands)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for as_of in sorted(runner.reports):
        p = out / f"eligibility_{as_of.isoformat()}.csv"
        write_eligibility(p, runner.reports[as_of].values())
        runner.result.outputs.append(p)
    lines = [f"line {e.line_no} | {e.error.code.value} | {e.error.message} | {e.raw}" for e in parse_errors]
    lines += runner.result.rejections
    lines.sort(key=lambda l: int(l.split()[1]))
    names = {s.student_id: s.name for s in ds.students}
    for (section, as_of), snaps in sorted(runner.registers.items()):
        p = out / f"register_{section}_{as_of.isoformat()}.csv"
        write_register(p, snaps, names)
        runner.result.outputs.append(p)
    for as_of in sorted(runner.shortages):
        p = out / f"shortage_{as_of.isoformat()}.csv"
        write_shortage(p, runner.shortages[as_of].values())
        runner.result.outputs.append(p)
    for as_of in sorted(runner.needed):
        p = out / f"periods_needed_{as_of.isoformat()}.csv"
        write_periods_needed(p, runner.needed[as_of].values())
        runner.result.outputs.append(p)
    for as_of in sorted(runner.biometric_flags):
        p = out / f"biometric_flags_{as_of.isoformat()}.csv"
        write_biometric_flags(p, runner.biometric_flags[as_of])
        runner.result.outputs.append(p)
    for name, text in sorted(runner.result.letters.items()):
        (out / "letters").mkdir(exist_ok=True)
        (out / "letters" / name).write_text(text, encoding="utf-8")
    (out / "audit.log").write_text("".join(l + "\n" for l in runner.result.audit), encoding="utf-8")
    (out / "rejections.log").write_text("".join(l + "\n" for l in lines), encoding="utf-8")
    runner.result.rejections = lines
    return runner.result

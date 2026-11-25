"""Command file parser. Grammar (§5, ASSUMED): `<filed_date> | <COMMAND> | key=value ...`.

Bad lines never crash the run (D-10): they are returned as E-BAD-CMD errors.
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from attendance_engine.domain.errors import CommandError, ErrorCode, InputFileError

REQUIRED_KEYS = {
    "APPLY_MEDICAL": {"student", "from", "to", "cert"},
    "APPLY_DUTY": {"student", "type", "date"},
    "APPLY_BEREAVEMENT": {"student", "from", "days"},
    "APPLY_CONDONATION": {"student", "course"},
    "CORRECT": {"student", "date", "period", "course", "status", "reason"},
    "PRINCIPAL_CORRECT": {"student", "date", "period", "course", "status", "reason"},
    "REPORT_REGISTER": {"section", "asof"},
    "REPORT_ELIGIBILITY": {"asof"},
    "REPORT_SHORTAGE": {"section", "asof"},
    "RUN_WARNINGS": {"month"},
    "PERIODS_NEEDED": {"student", "asof"},
    "FLAG_BIOMETRIC": {"asof"},
}
# APPLY_MEDICAL's cert may be empty: that is E-NO-CERT at validation time, not a parse error.
OPTIONAL_VALUE_KEYS = {"APPLY_MEDICAL": {"cert"}}


@dataclass(frozen=True)
class ParsedCommand:
    line_no: int
    filed_date: date
    name: str
    args: dict
    raw: str


@dataclass(frozen=True)
class ParseError:
    line_no: int
    raw: str
    error: CommandError


def parse_line(line_no: int, raw: str) -> ParsedCommand:
    """Parse one non-comment line or raise CommandError(E-BAD-CMD)."""
    def bad(msg):
        return CommandError(ErrorCode.BAD_CMD, f"line {line_no}: {msg}")

    parts = [p.strip() for p in raw.split("|")]
    if len(parts) != 3:
        raise bad("expected '<date> | <COMMAND> | key=value ...'")
    try:
        filed = date.fromisoformat(parts[0])
    except ValueError:
        raise bad(f"invalid date {parts[0]!r}")
    name = parts[1].upper()
    if name not in REQUIRED_KEYS:
        raise bad(f"unknown command {parts[1]!r}")
    args = {}
    for tok in parts[2].split():
        if "=" not in tok:
            raise bad(f"token {tok!r} is not key=value")
        k, v = tok.split("=", 1)
        args[k.strip().lower()] = v.strip()
    allowed_empty = OPTIONAL_VALUE_KEYS.get(name, set())
    missing = sorted(k for k in REQUIRED_KEYS[name] if k not in args and k not in allowed_empty)
    if name == "REPORT_ELIGIBILITY" and not ({"section", "student"} & args.keys()):
        missing.append("section/student")
    if missing:
        raise bad(f"{name} missing keys {missing}")
    return ParsedCommand(line_no, filed, name, args, raw)


def parse_commands(path) -> tuple[list[ParsedCommand], list[ParseError]]:
    """Parse a command file in file order. Returns (good commands, parse errors)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise InputFileError(f"cannot read {path}: {e}")
    good, errors = [], []
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            good.append(parse_line(n, line))
        except CommandError as e:
            errors.append(ParseError(n, line, e))
    return good, errors

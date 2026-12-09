"""Bonus: biometric punches with no attendance mark (§12.2, first clause only, D-21)."""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from attendance_engine.counting.period_counter import Counter
from attendance_engine.domain.models import BiometricPunch


def flag_biometric(counter: Counter, as_of: date) -> list[BiometricPunch]:
    """Punches on working days <= as_of by students who have NO attendance record for that date
    (any period, any status, corrections included). Sorted by student, date, time, direction."""
    known = {s.student_id for s in counter.ds.students}
    out = [p for p in counter.ds.biometric
           if p.student_id in known and p.date <= as_of and counter.cal.is_working_day(p.date)
           and not counter.has_mark(p.student_id, p.date, as_of)]
    return sorted(out, key=lambda p: (p.student_id, p.date, p.time, p.direction))


def write_biometric_flags(path: Path, punches: list[BiometricPunch]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["student_id", "date", "time", "direction"])
        for p in punches:
            w.writerow([p.student_id, p.date.isoformat(), p.time, p.direction])

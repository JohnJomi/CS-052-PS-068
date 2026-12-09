"""Attendance register and shortage list (§10, ASSUMED formats). Sorted by student_id, course_id."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Mapping

from config import rules
from attendance_engine.domain.enums import CourseStatus
from attendance_engine.domain.models import StudentSnapshot


def _pct(v) -> str:
    return "N/A" if v is None else f"{v:.2f}"


def write_register(path: Path, snapshots: Iterable[StudentSnapshot], names: Mapping[str, str]) -> None:
    """student_id,name,<course...>,overall. A course the student is not enrolled in is left blank."""
    snaps = sorted(snapshots, key=lambda s: s.student_id)
    courses = sorted({r.course_id for s in snaps for r in s.course_results})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["student_id", "name", *courses, "overall"])
        for s in snaps:
            by = {r.course_id: _pct(r.pct) for r in s.course_results}
            w.writerow([s.student_id, names.get(s.student_id, ""), *(by.get(c, "") for c in courses), _pct(s.overall_pct)])


def periods_short(attended: int, conducted: int) -> int:
    """Extra attended periods needed to reach MIN_COURSE_PCT on the CURRENT conducted count (D-20)."""
    need = (rules.MIN_COURSE_PCT * conducted + 99) // 100
    return max(0, need - attended)


def write_shortage(path: Path, snapshots: Iterable[StudentSnapshot]) -> None:
    """Rows for every course (and the OVERALL line) whose rounded percentage is below the minimum."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["student_id", "course_id", "conducted", "attended", "pct", "status", "periods_short"])
        for s in sorted(snapshots, key=lambda x: x.student_id):
            for r in sorted(s.course_results, key=lambda x: x.course_id):
                if r.status is not CourseStatus.NOT_APPLICABLE and r.pct < rules.MIN_COURSE_PCT:
                    w.writerow([s.student_id, r.course_id, r.conducted, r.attended, _pct(r.pct),
                                r.status.value, periods_short(r.attended, r.conducted)])
            if s.overall_pct is not None and s.overall_pct < rules.MIN_OVERALL_PCT:
                w.writerow([s.student_id, "OVERALL", s.overall_conducted, s.overall_attended,
                            _pct(s.overall_pct), s.semester_status.value,
                            periods_short(s.overall_attended, s.overall_conducted)])

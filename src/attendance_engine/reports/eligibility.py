"""Eligibility report (§10, ASSUMED format). Sorted by student_id then course_id; no floats."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from attendance_engine.domain.models import StudentSnapshot

HEADER = ["student_id", "course_id", "conducted", "attended", "pct", "status", "fee", "fine"]


def _pct(v) -> str:
    return "N/A" if v is None else f"{v:.2f}"


def write_eligibility(path: Path, snapshots: Iterable[StudentSnapshot]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEADER)
        for s in sorted(snapshots, key=lambda x: x.student_id):
            for r in sorted(s.course_results, key=lambda x: x.course_id):
                w.writerow([s.student_id, r.course_id, r.conducted, r.attended,
                            _pct(r.pct), r.status.value, r.fee, ""])
            w.writerow([s.student_id, "OVERALL", s.overall_conducted, s.overall_attended,
                        _pct(s.overall_pct), s.semester_status.value, s.total_fee, s.total_fine])

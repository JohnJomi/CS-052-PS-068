"""Bonus: classes still needed to reach the threshold (§12.1)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from config import rules
from attendance_engine.domain.enums import CourseStatus
from attendance_engine.domain.models import StudentSnapshot
from attendance_engine.eligibility.percent import pct


def periods_needed(attended: int, conducted: int, threshold: int = rules.MIN_OVERALL_PCT) -> int:
    """Smallest n >= 0 such that the ROUNDED pct of (attended+n)/(conducted+n) is >= threshold,
    assuming every future class is one period and attended.

    Closed form on the raw ratio: n = ceil((t*C - 100*A) / (100 - t)) (= 3C - 4A at t=75). Because the
    rule compares the rounded value, walk down while n-1 still passes, then up until n passes.
    """
    if conducted <= 0 or threshold >= 100:
        return 0
    n = max(0, -(-(threshold * conducted - 100 * attended) // (100 - threshold)))
    while n > 0 and pct(attended + n - 1, conducted + n - 1) >= threshold:
        n -= 1
    while pct(attended + n, conducted + n) < threshold:
        n += 1
    return n


def write_periods_needed(path: Path, snapshots: Iterable[StudentSnapshot]) -> None:
    """One row per course plus OVERALL; sorted by student_id then course_id."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["student_id", "course_id", "conducted", "attended", "pct", "periods_needed"])
        for s in sorted(snapshots, key=lambda x: x.student_id):
            for r in sorted(s.course_results, key=lambda x: x.course_id):
                if r.status is not CourseStatus.NOT_APPLICABLE:
                    w.writerow([s.student_id, r.course_id, r.conducted, r.attended, f"{r.pct:.2f}",
                                periods_needed(r.attended, r.conducted, rules.MIN_COURSE_PCT)])
            if s.overall_pct is not None:
                w.writerow([s.student_id, "OVERALL", s.overall_conducted, s.overall_attended,
                            f"{s.overall_pct:.2f}", periods_needed(s.overall_attended, s.overall_conducted)])

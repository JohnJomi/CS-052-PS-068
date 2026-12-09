"""Warning letter templates (§10). Formats live in ingest/ (D-08)."""
from __future__ import annotations

from attendance_engine.domain.enums import WarningLevel
from attendance_engine.domain.models import Student, WarningEvent


def letter_filename(event: WarningEvent) -> str:
    return f"{event.student_id}_{event.level.value}_{event.cutoff_date.isoformat()}.txt"


def render_letter(student: Student, event: WarningEvent) -> str:
    head = f"To: {student.name} ({student.student_id}), Section {student.section}\n"
    pct = f"{event.overall_pct:.2f}"
    when = event.cutoff_date.isoformat()
    if event.level is WarningLevel.W1:
        return (head + f"Subject: Attendance warning 1\n\nYour overall attendance at the {when} cut-off is "
                f"{pct}%, below 80%. Please improve it before the next cut-off.\n")
    if event.level is WarningLevel.W2:
        return (head + f"CC: {student.parent_email}\nSubject: Attendance warning 2\n\nYour overall attendance at the "
                f"{when} cut-off is {pct}%, below the required 75%. Your parent/guardian is copied on this letter.\n")
    return (f"To: {student.parent_email}\nCC: {student.name} ({student.student_id})\n"
            f"Subject: Parent meeting notice\n\nOverall attendance of {student.name} was below 75% at three "
            f"cut-offs; the latest at {when} is {pct}%. You are requested to meet the department.\n")

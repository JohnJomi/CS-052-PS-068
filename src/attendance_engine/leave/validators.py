"""Command-time validation. Each function raises CommandError(code) or returns None."""
from __future__ import annotations

from datetime import date, timedelta

from config import rules
from attendance_engine.domain.errors import CommandError, ErrorCode


def check_freeze(filed: date, freeze: date) -> None:
    """BR-12: filing ON the freeze date is allowed (Q-09); later is rejected."""
    if filed > freeze:
        raise CommandError(ErrorCode.FREEZE, f"filed {filed} after freeze {freeze}")


def validate_medical(filed: date, from_: date, to: date, cert: str, freeze: date) -> None:
    """BR-04: certificate required; filed within MEDICAL_APPLY_DAYS of return (to + 1, Q-13)."""
    check_freeze(filed, freeze)
    if not cert:
        raise CommandError(ErrorCode.NO_CERT, "certificate reference is mandatory")
    if to < from_:
        raise CommandError(ErrorCode.BAD_CMD, f"to {to} is before from {from_}")
    deadline = to + timedelta(days=1 + rules.MEDICAL_APPLY_DAYS)
    if filed > deadline:
        raise CommandError(ErrorCode.LATE_MED, f"filed {filed}, deadline {deadline}")

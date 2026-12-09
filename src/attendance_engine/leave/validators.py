"""Command-time validation. Each function raises CommandError(code) or returns None."""
from __future__ import annotations

from datetime import date, timedelta

from config import rules
from attendance_engine.domain.enums import ODType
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


def validate_duty(filed: date, freeze: date, otype: ODType, d: date, approved_types: set,
                  is_final_year: bool, drive_dates: set, existing_pool_days: list) -> None:
    """BR-05/06: duty needs an approval of that type for that exact date (E-NO-OD).

    PLACEMENT additionally needs a final-year student and a listed drive date (E-NO-OD).
    Sports/NCC/NSS days outside the first DUTY_CAP_DAYS (chronological, shared by all courses)
    get no credit: E-CAP-DUTY. (A new earlier day can displace a later pool day.)
    """
    if otype is ODType.OTHER:
        raise CommandError(ErrorCode.BAD_CMD, "type must be SPORTS/NCC/NSS/PLACEMENT")
    check_freeze(filed, freeze)
    if otype not in approved_types:
        raise CommandError(ErrorCode.NO_OD, f"no approved {otype.value} OD on {d}")
    if otype is ODType.PLACEMENT:
        if not is_final_year or d not in drive_dates:
            raise CommandError(ErrorCode.NO_OD, "placement duty needs a final-year student and a listed drive date")
        return
    days = sorted(set(existing_pool_days) | {d})
    if d not in days[:rules.DUTY_CAP_DAYS]:
        raise CommandError(ErrorCode.CAP_DUTY, f"{d} is beyond the {rules.DUTY_CAP_DAYS}-day duty pool")


def validate_bereavement(filed: date, from_: date, days: int, freeze: date, already_used: bool) -> None:
    """BR-06: at most BEREAVE_MAX_DAYS consecutive calendar days, filed within BEREAVE_APPLY_DAYS of
    the first day, once per semester. No documents needed."""
    check_freeze(filed, freeze)
    if days < 1 or days > rules.BEREAVE_MAX_DAYS:
        raise CommandError(ErrorCode.BRV_LEN, f"{days} day(s); allowed 1..{rules.BEREAVE_MAX_DAYS}")
    if (filed - from_).days > rules.BEREAVE_APPLY_DAYS:
        raise CommandError(ErrorCode.LATE_BRV, f"filed {filed}, {(filed - from_).days} days after {from_}")
    if already_used:
        raise CommandError(ErrorCode.BRV_ONCE, "bereavement already used this semester")


def validate_correction(filed: date, freeze: date, by_principal: bool) -> None:
    """BR-12: a faculty CORRECT filed after the freeze date needs a principal command."""
    if not by_principal and filed > freeze:
        raise CommandError(ErrorCode.PRINCIPAL_REQ, f"filed {filed} after freeze {freeze}")

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from attendance_engine.domain.enums import ODType, Weekday, SemesterStatus
from attendance_engine.domain.errors import CommandError, ErrorCode
from attendance_engine.domain.models import (
    BereavementApplication,
    SemesterConfig,
    TimetableSlot,
)
from attendance_engine.domain.enums import ApplicationStatus


def test_lab_slot_weight_is_two():
    assert TimetableSlot("A", Weekday.MON, 1, "CS1", True).weight() == 2
    assert TimetableSlot("A", Weekday.MON, 1, "CS1", False).weight() == 1


def test_freeze_date_is_exam_minus_7():
    sem = SemesterConfig(date(2026, 7, 1), date(2026, 11, 30), date(2026, 11, 20))
    assert sem.freeze_date() == date(2026, 11, 13)


def test_models_are_frozen():
    slot = TimetableSlot("A", Weekday.MON, 1, "CS1", False)
    with pytest.raises(FrozenInstanceError):
        slot.period_no = 2  # type: ignore[misc]


def test_weekday_from_date():
    assert Weekday.from_date(date(2026, 11, 25)) is Weekday.WED


def test_duty_od_types():
    assert ODType.SPORTS.is_duty and ODType.PLACEMENT.is_duty
    assert not ODType.OTHER.is_duty


def test_bereavement_covered_dates():
    app = BereavementApplication(1, "S1", date(2026, 8, 3), ApplicationStatus.ACCEPTED,
                                 from_date=date(2026, 8, 1), days=3)
    assert app.covered_dates() == [date(2026, 8, 1), date(2026, 8, 2), date(2026, 8, 3)]


def test_semester_status_precedence_order():
    assert list(SemesterStatus)[0] is SemesterStatus.SEMESTER_DETAINED
    assert list(SemesterStatus)[-1] is SemesterStatus.ELIGIBLE


def test_command_error_carries_code():
    err = CommandError(ErrorCode.FREEZE, "filed after freeze")
    assert err.code.value == "E-FREEZE"
    assert "E-FREEZE" in str(err)

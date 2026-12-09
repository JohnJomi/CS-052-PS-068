from datetime import date

from builders import MON, TUE, holiday, make_ds, slot, working_saturday
from attendance_engine.calendar_svc import Calendar


def cal(**kw):
    return Calendar(make_ds(**kw))


def test_weekday_is_working_and_sunday_is_not():
    c = cal()
    assert c.is_working_day(date(2026, 7, 6))       # Mon
    assert not c.is_working_day(date(2026, 7, 12))  # Sun


def test_holiday_is_not_a_working_day():
    c = cal(calendar=[holiday(date(2026, 7, 13))])
    assert not c.is_working_day(date(2026, 7, 13))
    assert c.timetable_for(date(2026, 7, 13), "A") == []


def test_plain_saturday_is_off_but_declared_working_saturday_is_on():
    assert not cal().is_working_day(date(2026, 7, 11))
    assert cal(calendar=[working_saturday(date(2026, 7, 11))]).is_working_day(date(2026, 7, 11))


def test_working_saturday_uses_replaced_weekday_timetable():
    c = cal(timetable=[slot(MON, 1, "C1"), slot(TUE, 1, "C2")],
            calendar=[working_saturday(date(2026, 7, 11), replaces=TUE)])
    assert [s.course_id for s in c.timetable_for(date(2026, 7, 11), "A")] == ["C2"]


def test_outside_semester_is_not_working():
    c = cal()
    assert not c.is_working_day(date(2026, 6, 29))  # Mon before start
    assert not c.is_working_day(date(2026, 11, 23))  # Mon after end


def test_freeze_date_is_exam_start_minus_seven_days():
    assert cal().freeze_date() == date(2026, 11, 3)

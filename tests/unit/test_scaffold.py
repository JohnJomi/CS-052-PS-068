import attendance_engine
from config import rules


def test_package_importable():
    assert attendance_engine.__doc__


def test_rule_constants_present():
    assert rules.LATE_GRACE_MIN == 10
    assert rules.MIN_COURSE_PCT == 75
    assert rules.CONDONE_BANDS[0] == (70, 75, 500)

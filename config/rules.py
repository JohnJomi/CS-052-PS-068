"""All business-rule thresholds and interpretation flags (architecture §4, §13).

Change a rule live by editing one constant here; no magic numbers elsewhere.
"""

# BR-02
LATE_GRACE_MIN = 10

# BR-08
MIN_COURSE_PCT = 75
MIN_OVERALL_PCT = 75

# BR-09: (low_inclusive, high_exclusive, fee_rs)
CONDONE_BAND_1 = (70, 75, 500)
CONDONE_BAND_2 = (65, 70, 1000)
CONDONE_BANDS = (CONDONE_BAND_1, CONDONE_BAND_2)
MAX_CONDONED = 2
DETAIN_SEM_AT = 3

# BR-04 / BR-05 / BR-06
MEDICAL_CAP_PCT = 15
DUTY_CAP_PCT = 10
DUTY_CAP_DAYS = 20
BEREAVE_MAX_DAYS = 5
MEDICAL_APPLY_DAYS = 7
BEREAVE_APPLY_DAYS = 3

# BR-10
WARN1_BELOW = 80
WARN2_BELOW = 75
PARENT_MEETING_MONTHS = 3

# BR-11
FINE_START_DAY = 3
FINE_PER_DAY = 100
FINE_CAP = 2000

# BR-12
FREEZE_DAYS = 7

# BR-03
LATERAL_WINDOW_DAYS = 30

# Interpretation flags (open questions, see DECISIONS.md)
HOLIDAY_BREAKS_STREAK = True   # Q-01
SUNDAY_BREAKS_STREAK = False   # Q-15
LAB_WEIGHT = 2                 # BR-01
PCT_DECIMALS = 2               # BR-07

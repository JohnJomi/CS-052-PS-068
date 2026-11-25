# CS-052 / PS-068: Student Attendance & Condonation / Eligibility Engine
**System Architecture & Implementation Plan** (read this file first; it is meant to give any engineer or AI agent the full picture)

- Team: CS-052 (Joel Biju Kainikat, John Jomi, Jom Donson), Section 6BTCS C, CHRIST (Deemed to be University)
- Run by: 10 SECONDS capstone (mandatory placement project, 4 weeks, ~8-10 h/week)
- Language: **Python 3.10+** for the whole project. Tests: **pytest**. Standard library only, plus pytest.
- Repo name (required): `CS-052-PS-068`
- Status of this doc: Week-1 design baseline. **File formats in §4 and §5 are ASSUMED** until 10 SECONDS shares sample files (Week 2). All format knowledge is isolated in `ingest/`, so changing it must not touch the rule engine.

---

## 1. Project in one paragraph

A **command-file-driven backend, no UI**. It reads master data (students, courses, timetable, calendar) and ~40,000 attendance records, then executes a **command file** (leave applications, condonation applications, principal corrections, report requests). For any requested **as-of date** it computes per-course and overall attendance under 12 business rules (BR-01..BR-12), decides exam eligibility / condonation / detention, computes fees and fines, and writes registers, shortage lists and warning letters. Output must **match 10 SECONDS' expected files exactly** (hidden tests included), so determinism, exact rounding and exact tie-breaking matter more than anything else.

Grading (100): rule correctness 40, domain design 20, validation/edge cases 15, tests 10, code quality + Git 5, viva 10. Pass 50. **Auto-fail:** code similarity with another team > 40%, or being unable to change your own code live in the viva.

---

## 2. Deliverables checklist (what the repo must contain at the end)

| Week | Deliverable |
|---|---|
| 1 | Design doc: glossary, class diagram, state diagram (main entity), BR-01..BR-12, module owners. Review before coding. Start decision log. |
| 2 | Repo `CS-052-PS-068` link replied on the assignment thread. Core flows on sample data. Unit tests for main rules. All members commit. |
| 3 | Every rule implemented. All specified edge cases handled with clear outcome or error. One+ test per rule ID. |
| 4 | README (run instructions), final design PDF, single-command test suite (`pytest`), decision log (10-20 one-liners), 5-min demo video link (main flow + 2 edge cases). Reply on the same thread, subject **`CS-052 – Final Submission`**. 15-min viva per student with a live code change. |

All queries go as replies on the Email-2 assignment thread (not the reminder, not a new thread).

---

## 3. Glossary

| Term | Meaning |
|---|---|
| Period | One timetable slot taught by faculty. A **lab session counts as 2 periods**. |
| Conducted | A timetable period that faculty marked **for the section** on a working day (at least one attendance record exists for that section/date/period/course), and that falls inside the student's counting window (BR-03). Derived at class level, not from the student's own record: a missing student record inside the window = absent. |
| Attended | Conducted periods credited as present (present, late <= 10 min, approved non-duty OD) plus approved adjustments (duty, bereavement). |
| Full-day absence | A working day on which the student is absent (after BR-02) in **every** period conducted for their section that day. Used only for fines (BR-11). |
| Faculty-marked | A period only counts if a faculty attendance record exists for it. |
| OD | On-duty. Counts as present **only with an approval for that exact date**. |
| Working Saturday | A Saturday that follows the timetable of a *replaced weekday*. |
| Lateral-entry | Student admitted directly into a later year. Special late-joiner window (30 days). |
| Medical removal | Approved medical periods are subtracted from **both** attended and conducted (cap 15%/course). |
| Duty credit | Approved sports/NCC/NSS/placement periods credited as attended. |
| Condonation | Paid exception letting a course at 65-74.99% pass: Rs 500 (70-74.99), Rs 1000 (65-69.99). Max 2 courses. |
| Detained (course) | Below 65%, or a third condonable course. |
| Semester detention | 3 or more detained courses. |
| Cut-off | Monthly date at which overall attendance is checked for warnings. |
| Freeze date | `exam_start - 7 days`. After it, applications are rejected and corrections need a logged principal command. |
| Absence streak | Consecutive working days of full-day absence without approved leave (fine logic). |
| As-of date | The date for which a report is computed. Everything is a pure function of (data, commands, as-of date). |

---

## 4. Input files (ASSUMED schema, change in `ingest/` only)

All CSV, UTF-8, header row, dates `YYYY-MM-DD`, times `HH:MM`.

| File | Columns |
|---|---|
| `students.csv` | `student_id,name,section,year,entry_type(REGULAR/LATERAL),admission_date,is_final_year(Y/N),parent_email` |
| `courses.csv` | `course_id,name,type(THEORY/LAB)` |
| `enrollments.csv` | `student_id,course_id` |
| `timetable.csv` | `section,weekday(MON..SAT),period_no,course_id,is_lab(Y/N)` |
| `calendar.csv` | `date,kind(HOLIDAY/WORKING_SATURDAY/SEM_START/SEM_END/EXAM_START),replaces_weekday(optional)` |
| `attendance.csv` | `date,period_no,course_id,student_id,status(P/A/L/OD),minutes_late(optional),marked_by` |
| `od_approvals.csv` | `student_id,date,type(SPORTS/NCC/NSS/PLACEMENT/OTHER),approved(Y/N)` |
| `placement_drives.csv` | `date,drive_name` |
| `biometric.csv` (bonus) | `student_id,date,time,direction(IN/OUT)` |
| `commands.txt` | one command per line, see §5 |

**Config** (`config/rules.py`, constants, not magic numbers in code):
`LATE_GRACE_MIN=10, MIN_COURSE_PCT=75, MIN_OVERALL_PCT=75, CONDONE_BAND_1=(70,75,500), CONDONE_BAND_2=(65,70,1000), MAX_CONDONED=2, DETAIN_SEM_AT=3, MEDICAL_CAP_PCT=15, DUTY_CAP_PCT=10, DUTY_CAP_DAYS=20, BEREAVE_MAX_DAYS=5, MEDICAL_APPLY_DAYS=7, BEREAVE_APPLY_DAYS=3, WARN1_BELOW=80, WARN2_BELOW=75, FINE_START_DAY=3, FINE_PER_DAY=100, FINE_CAP=2000, FREEZE_DAYS=7, LATERAL_WINDOW_DAYS=30`.
Viva-friendly: a live rule change should usually be a one-constant or one-function edit.

## 5. Command file (ASSUMED grammar)

```
<filed_date> | <COMMAND> | key=value key=value ...
```
Lines starting with `#` are comments. Processed **in file order**; each command is validated, then accepted or rejected with an error code written to the output log.

| Command | Keys | Effect |
|---|---|---|
| `APPLY_MEDICAL` | `student, from, to, cert` | Medical leave. Must be filed within 7 days of return; `cert` mandatory. |
| `APPLY_DUTY` | `student, type(SPORTS/NCC/NSS), date` | Duty credit request (needs matching approval). |
| `APPLY_BEREAVEMENT` | `student, from, days(<=5)` | Once per semester; filed within 3 days; no documents. |
| `APPLY_CONDONATION` | `student, course` | Condonation request for a course in a condonable band. |
| `CORRECT` | `student, date, period, course, status, reason` | Pre-freeze attendance correction (faculty). Rejected with `E-PRINCIPAL-REQ` if filed after the freeze date. Logged. |
| `PRINCIPAL_CORRECT` | `student, date, period, course, status, reason` | Post-freeze attendance correction; written to audit log. |
| `REPORT_REGISTER` | `section, asof` | Attendance register. |
| `REPORT_ELIGIBILITY` | `section/student, asof` | Eligibility + fees + fines. |
| `REPORT_SHORTAGE` | `section, asof` | Shortage list. |
| `RUN_WARNINGS` | `month (YYYY-MM)` | Warning letters for that month's cut-off. |
| `PERIODS_NEEDED` *(bonus)* | `student, asof` | Classes needed to reach 75%. |
| `FLAG_BIOMETRIC` *(bonus)* | `asof` | Biometric punches with no period mark. |

---

## 6. Architecture

### 6.1 Principles
1. **Pure core.** `compute(state, as_of) -> Snapshot` has no I/O and no hidden state. Same input = same output, which is what makes "any requested date" and "warnings are once per semester" reproducible.
2. **Event-sourced applications.** Commands never mutate attendance rows. Accepted commands are appended to an `ApplicationLedger`; the calculator reads attendance + ledger.
3. **Replay for statefulness.** Anything "once per semester" (warning levels, bereavement, fine cap) is computed by replaying cut-offs / events in date order up to the requested date, never by stored flags. Running `RUN_WARNINGS 2026-10` alone equals running Aug, Sep, Oct in sequence.
4. **Exact arithmetic.** Integer period counts; caps via integer math; percentages via `Decimal` with `ROUND_HALF_UP` to 2 dp.
5. **Rules as small named functions** (`br01_...`, `br04_...`), each with a docstring citing its rule ID and a matching test, so a viva "change this rule live" is a small edit.
6. **Format isolation.** Parsers/writers in `ingest/`; core knows only domain objects.

### 6.2 Layers and modules

```
CS-052-PS-068/
  README.md   DECISIONS.md   docs/design.pdf   docs/design.md
  config/rules.py                 # all thresholds/constants (§4)
  src/attendance_engine/
    main.py                       # CLI: python -m attendance_engine --data DIR --commands FILE --out DIR
    domain/                       # M1: entities, enums, value objects (dataclasses, frozen)
      models.py  enums.py  errors.py
    ingest/                       # M1: loaders + writers (CSV/text), the only place formats live
      loaders.py  command_parser.py  writers.py  letters.py
    calendar_svc/                 # M2: working-day logic
      calendar.py                 # is_working_day, timetable_for(date, section), freeze_date
    counting/                     # M2: BR-01, BR-02, BR-03
      period_counter.py
    leave/                        # M3: BR-04, BR-05, BR-06
      medical.py  duty.py  bereavement.py  ledger.py  validators.py
    eligibility/                  # M3: BR-07, BR-08, BR-09
      percent.py  course_status.py  condonation.py  semester.py
    discipline/                   # M1: BR-10, BR-11, BR-12
      warnings.py  fines.py  freeze.py  audit.py
    reports/                      # M1: register, shortage, eligibility, letters
    bonus/                        # optional: periods_needed.py, biometric.py
  tests/  unit/ per BR  | edge/ named edge cases | integration/ sample data | golden/ expected outputs
```
**Ownership:** the three groups M1/M2/M3 above are the suggested seam. Joel plans to build all of it. Note the capstone grades **each member individually** (viva on own modules + live code change) and requires all three members to commit, so John and Jom should each be able to explain and edit one group.

### 6.3 Domain model (class diagram)

```mermaid
classDiagram
  class Student { student_id; name; section; year; entry_type; admission_date; is_final_year; parent_email }
  class Course { course_id; name; type }
  class Enrollment { student_id; course_id }
  class Section { section_id }
  class TimetableSlot { weekday; period_no; is_lab; weight() }
  class CalendarDay { date; kind; replaces_weekday }
  class SemesterConfig { start; end; exam_start; freeze_date() }
  class AttendanceRecord { date; period_no; status; minutes_late; marked_by }
  class ODApproval { date; type; approved }
  class Application { <<abstract>> id; filed_date; status; reason_code }
  class MedicalApplication { from; to; cert_ref }
  class DutyApplication { type; date }
  class BereavementApplication { from; days }
  class CondonationApplication { course_id }
  class Correction { date; period_no; new_status; reason; by_principal }
  class StudentSnapshot { as_of; overall_pct; semester_status; total_fee; total_fine }
  class CourseResult { conducted; attended; pct; status; fee }
  class WarningEvent { level; cutoff_date; overall_pct }

  Section "1" --> "*" Student : contains
  Section "1" --> "*" TimetableSlot : follows
  Student "1" --> "*" Enrollment
  Course "1" --> "*" Enrollment
  TimetableSlot "*" --> "1" Course
  Student "1" --> "*" AttendanceRecord
  AttendanceRecord "*" --> "1" Course
  Student "1" --> "*" ODApproval
  Student "1" --> "*" Application : files
  Application <|-- MedicalApplication
  Application <|-- DutyApplication
  Application <|-- BereavementApplication
  Application <|-- CondonationApplication
  CondonationApplication "*" --> "1" Course
  Student "1" --> "*" Correction
  SemesterConfig "1" --> "*" CalendarDay
  Student "1" --> "*" StudentSnapshot : computed per as_of
  StudentSnapshot "1" *-- "*" CourseResult
  Student "1" --> "0..3" WarningEvent : one per level per semester
```

Field reference:
```
Student(student_id, name, section, year, entry_type, admission_date, is_final_year, parent_email)
Course(course_id, name, type)
Enrollment(student_id, course_id)
TimetableSlot(section, weekday, period_no, course_id, is_lab)         weight = 2 if is_lab else 1
CalendarDay(date, kind, replaces_weekday?)
AttendanceRecord(date, period_no, course_id, student_id, status, minutes_late?, marked_by)
ODApproval(student_id, date, type, approved)
Application (abstract): id, student_id, filed_date, status(ACCEPTED/REJECTED), reason_code
  MedicalApplication(from, to, cert_ref)
  DutyApplication(type, date)
  BereavementApplication(from, days)
  CondonationApplication(course_id)
Correction(student_id, date, period_no, course_id, new_status, reason, by_principal, logged_at)
SemesterConfig(start, end, exam_start) -> freeze_date = exam_start - 7d
CourseResult(course_id, conducted, attended, pct, status, fee)
StudentSnapshot(student_id, as_of, course_results[], overall_conducted, overall_attended,
                overall_pct, semester_status, total_fee, total_fine, flags[])
WarningEvent(student_id, level(1/2/3), cutoff_date, overall_pct)
```

### 6.4 State diagrams

Time (the attendance window) and outcome (eligibility) are separate concerns, so there are three diagrams. The **main entity** for the Week-1 submission is the student's semester status (diagram C).

**A. Attendance window (per semester, time-driven)**
```mermaid
stateDiagram-v2
  [*] --> OPEN : sem_start
  OPEN --> OPEN : APPLY_* / CORRECT accepted (filed <= freeze_date)
  OPEN --> FROZEN : date > freeze_date (exam_start - 7d)
  FROZEN --> FROZEN : APPLY_* rejected (E-FREEZE), CORRECT rejected (E-PRINCIPAL-REQ)
  FROZEN --> FROZEN : PRINCIPAL_CORRECT accepted + audit log
  FROZEN --> [*] : exam_start
```

**B. Course status (per student per course, re-derived for every as-of date)**
```mermaid
stateDiagram-v2
  [*] --> Evaluate
  Evaluate --> ELIGIBLE : pct >= 75.00
  Evaluate --> CONDONABLE : 65.00 <= pct < 75.00
  Evaluate --> DETAINED : pct < 65.00
  CONDONABLE --> CONDONED : application accepted and condoned_count < 2 (fee Rs 500 / Rs 1000)
  CONDONABLE --> DETAINED : 3rd condonable course (slots exhausted)
  CONDONABLE --> SHORT : no application yet (reported in shortage list)
```

**C. Semester status (main entity: Student, derived from all course states + overall %)**
```mermaid
stateDiagram-v2
  [*] --> Evaluate
  Evaluate --> SEMESTER_DETAINED : detained_courses >= 3
  Evaluate --> NOT_ELIGIBLE : 1-2 detained courses, OR overall < 75.00, OR any course still SHORT
  Evaluate --> ELIGIBLE_WITH_CONDONATION : no detained/short course, >= 1 CONDONED, overall >= 75.00
  Evaluate --> ELIGIBLE : every course >= 75.00 and overall >= 75.00
```
Precedence when several apply: `SEMESTER_DETAINED > NOT_ELIGIBLE > ELIGIBLE_WITH_CONDONATION > ELIGIBLE`. NOT_ELIGIBLE means "barred from the exam in the detained course(s)" (or all exams if overall < 75, Q-08); it is **not** semester detention.

**D. Warning level (per student per semester, replay-derived)**: `NONE -> W1 (overall < 80) -> W2 (overall < 75, CC parents) -> PARENT_MEETING (3rd cut-off month < 75)`. Each level issued at most once; a student may jump straight from NONE to W2 (W1 is then also recorded as passed, see Q-16).

---

## 7. Core algorithm: `compute_snapshot(student, as_of)`

```
0. Gather: attendance records with date <= as_of; corrections (CORRECT / PRINCIPAL_CORRECT) filed <= as_of,
   applied as overrides on top of records; accepted ledger entries filed <= as_of.
   Build the CONDUCTED SET at class level: (section, date, period, course) such that the date is a working
   day (not holiday; working Saturday uses replaced weekday's timetable) and at least one faculty record
   exists for that section/date/period/course (BR-01). Weight = 2 for lab slots.

1. Semester-wide duty-day selection (BR-05), done ONCE before the per-course loop:
   approved SPORTS/NCC/NSS duty days for the student, sorted by date, keep the first 20 distinct days
   (DUTY_CAP_DAYS). Days beyond 20 -> credit 0 (logged as E-CAP-DUTY). Placement days (final-year,
   listed drive date) and bereavement days are NOT part of this 20-day pool.

2. For each enrolled course c:
   2.1  Counting window (BR-03): window_start = admission_date for late joiners; lateral-entry students use
        admission_date while day_index(as_of) <= 30, else sem_start. Conducted slots before window_start are ignored.
   2.2  Base marking (BR-01/02) over conducted slots in window:
        P -> attended; L with minutes_late <= 10 -> attended; L > 10 -> absent; A -> absent;
        missing student record for a conducted slot -> absent.
        OD: if the OD is a duty type (SPORTS/NCC/NSS/PLACEMENT) -> treat as ABSENT here, credited later in 2.4
            (this is what keeps the duty caps effective; no double counting).
            other OD type with approval for that date -> attended; without approval -> absent (E-NO-OD flag).
        => conducted0, attended0, list of absent slots.
   2.3  Medical removal (BR-04): candidate slots = conducted slots inside approved medical windows,
        absent ones first, then chronological (Q-12). cap_m = floor(15 * conducted0 / 100).
        removed = first cap_m candidates. conducted1 = conducted0 - |removed|;
        attended1 = attended0 - |removed that were attended|.
   2.4  Credits, using conducted1 (BR-05/06/07), in this order:
        a) Bereavement: absent slots on approved bereavement days (<= 5 consecutive calendar days,
           once/semester) -> attended. Outside duty caps (Q-06).
        b) Placement duty (final-year, listed drive dates): absent slots on those dates -> attended, uncapped.
        c) Sports/NCC/NSS: absent slots on the days selected in step 1;
           cap_d = floor(10 * conducted1 / 100); credits = min(those slots, cap_d), chronological.
        attended2 = attended1 + a + b + c.  Slots removed in 2.3 can never be credited again.
   2.5  pct = round_half_up(attended2 * 100 / conducted1, 2). conducted1 == 0 -> pct = N/A, course excluded.

3. overall = round_half_up(sum(attended2) * 100 / sum(conducted1), 2)  (pooled, Q-05).
4. Course status (diagram B, BR-09): walk CONDONATION applications in command order; first two valid ones
   become CONDONED with band fee; further condonable courses become DETAINED.
5. Semester status (diagram C, BR-08): apply precedence SEMESTER_DETAINED > NOT_ELIGIBLE > ELIGIBLE_WITH_CONDONATION > ELIGIBLE.
6. Fines (BR-11): walk working days in order; a day counts toward a streak if it is a FULL-DAY ABSENCE (absent in
   every slot conducted for the section that day) and not covered by approved medical/duty/bereavement leave.
   Approved leave or a present day resets the streak; holidays/Sundays follow HOLIDAY_BREAKS_STREAK /
   SUNDAY_BREAKS_STREAK (Q-01, Q-15). Fine Rs 100 for streak day >= 3; running semester total capped at Rs 2000.
7. Warnings (BR-10): for each monthly cut-off <= as_of, compute overall at that cut-off (steps 0-3 with
   as_of = cut-off) and advance the warning state machine (diagram D).
8. Freeze (BR-12) is enforced at command-validation time, not here.
```
**Why medical before duty (viva answer):** medical removal *shrinks the denominator* and the duty cap is a percentage of conducted periods. Doing medical first gives a smaller conducted base, hence a smaller duty cap; doing duty first would inflate the cap. See Example A.

---

## 8. Business rules BR-01..BR-12 (numbered, with implementation notes)

| ID | Rule | Notes / decision |
|---|---|---|
| **BR-01** | Count only faculty-marked periods. Ignore holidays. On a working Saturday use the replaced weekday's timetable. A lab = 2 periods. | `calendar.timetable_for(date, section)`; conducted is decided per section (any faculty record for that slot), not per student. Slot with no record for anyone = not conducted. |
| **BR-02** | Late arrival up to and including 10 min = present. OD = present only with approval for that date. | `minutes_late <= 10`. 11 = absent. Exactly 10 is a named edge test. Duty-type ODs are not handled here; they go through BR-05/06 caps. |
| **BR-03** | Late joiners: count from admission date. Lateral-entry: from admission through day 30; from day 31, count from semester start. | Day index = `(as_of - admission_date).days + 1`. Works only because conducted is class-level (§7 step 0): before the window, slots are ignored; inside it, missing records are absences. See Q-03. |
| **BR-04** | Medical: apply within 7 days of return, certificate ref required. Remove approved periods from attended AND conducted, capped at 15%/course. | Floor of fractional cap (Q-02). |
| **BR-05** | Sports/NCC/NSS duty counts as present, capped at 20 days/semester and 10%/course. | 20-day pool chosen once per semester (chronological, §7 step 1); 10% cap per course on post-medical conducted. |
| **BR-06** | Placement duty uncapped only for final-year students on listed drive dates. Bereavement: up to 5 consecutive calendar days, once/semester, apply within 3 days, no documents. | Bereavement = present-credit applied after medical removal, before duty, outside duty caps (Q-06). |
| **BR-07** | Order: medical removal -> duty credits (on post-medical conducted) -> percentage rounded to 2 dp. | Single function `adjusted_counts()` enforces order. |
| **BR-08** | Eligible iff every course is >= 75% **or condoned**, and overall >= 75%. Condonation changes a course's status, never its percentage. | Compare the **rounded** 2-dp value (75.00 vs 74.99). Outcome states in diagram C. |
| **BR-09** | 70-74.99 condonable Rs 500; 65-69.99 Rs 1000; < 65 detained. Max 2 condoned; a 3rd condonable course becomes detained; >= 3 detained courses = semester detention. | Application order decides which 2 are condoned (Q-04). |
| **BR-10** | At monthly cut-offs, overall < 80 = warning 1; < 75 = warning 2 (copy parents); 3rd month < 75 = parent meeting. Each level once per semester. | Replay cut-offs chronologically (Q-07). |
| **BR-11** | Uninterrupted full-day absences without approved leave: Rs 100/day from day 3, capped Rs 2000/semester. | "Full-day absence" = absent in every conducted slot that day (glossary). Holiday/Sunday handling are config flags (Q-01, Q-15). Approved leave resets the streak. |
| **BR-12** | Freeze 7 days before exams: later applications rejected; later corrections need a logged principal command. | Freeze date itself is **allowed** (Q-09). |

### Error codes (command rejections, written to `output/rejections.log`)
`E-FREEZE` filed after freeze date | `E-LATE-MED` filed > 7 days after return | `E-NO-CERT` missing certificate | `E-LATE-BRV` > 3 days | `E-BRV-ONCE` second bereavement | `E-BRV-LEN` > 5 days | `E-NO-OD` OD without approval | `E-CAP-DUTY` duty cap exceeded (partial credit noted) | `E-NOT-CONDONABLE` course not in a condonable band | `E-CONDONE-MAX` third condonation | `E-NO-STUDENT` / `E-NO-COURSE` unknown ids | `E-PRINCIPAL-REQ` post-freeze correction without principal command | `E-BAD-CMD` parse error.
Never crash on a bad line: record the error and continue.

---

## 9. Worked calculation examples (use as golden tests)

**Example A: order matters (medical -> duty).** Course: conducted 60, attended 38 (22 absent). Medical absent periods 12, duty-approved absent periods 8.
- Correct order: medical cap = floor(15% x 60) = 9 -> remove 9: conducted 51, attended 38. Duty cap = floor(10% x 51) = 5 -> attended 43. **43/51 = 84.31%.**
- Wrong order (duty first): duty cap = 10% x 60 = 6 -> attended 44; then medical 9: conducted 51. 44/51 = **86.27%**. The difference proves the order is not cosmetic.

**Example B: fractional medical cap.** Conducted 50, attended 33, medical absent 8. Cap = 15% x 50 = 7.5 -> floor 7. Conducted 43, attended 33 -> **76.74%** (eligible). If 8 were removed it would be 33/42 = 78.57%. The floor/round choice flips nothing here but can at boundaries, so it is logged as decision D-02.

**Example C: caps change eligibility.** Conducted 40, attended 29 = 72.50% (condonable, Rs 500). Medical removal of 4 absent periods (cap 6): 29/36 = **80.56%** -> plain eligible, no fee.

**Example D: three detained after two condoned.** Courses: A 72.00 (condonable), B 68.00 (condonable), C 71.00 (condonable), D 60.00, E 80.00, F 62.00; applications filed A, B, C in that order.
A condoned (Rs 500), B condoned (Rs 1000), C third condonable -> detained. Detained = {C, D, F} = 3 -> **SEMESTER_DETAINED**. Total fee still reports Rs 1500 for A+B (state this explicitly in output; Q-10).

**Example E: fine streak with a holiday.** Student absent Mon, Tue, (Wed holiday), Thu, Fri, no approved leave.
- Holiday **breaks** streak (default flag): streaks of 2 and 2 -> Rs 0.
- Holiday **neutral**: one streak of 4 -> days 3 and 4 -> Rs 200.
Cap: total fines per semester <= Rs 2000.

**Example F: lab weight.** One 3-hour lab = 2 periods. Present: +2/+2. Absent: +0/+2.

**Example G: rounding.** pct = `Decimal(attended*100)/Decimal(conducted)` quantized to `0.01` with `ROUND_HALF_UP`. A raw 74.995% becomes 75.00 and is eligible; a raw 74.994% becomes 74.99 and is not (see Q-11).

---

## 10. Output specification (ASSUMED, align to expected files in Week 2)

`output/` is created per run:
- `register_<section>_<asof>.csv`: `student_id,name,<course1>,...,overall`
- `eligibility_<asof>.csv`: `student_id,course_id,conducted,attended,pct,status,fee` + a per-student summary row (`overall_pct, semester_status, total_fee, total_fine`)
- `shortage_<asof>.csv`: students/courses below 75 with how many periods short
- `letters/<student>_<level>_<cutoff>.txt`: warning letters (templates in `ingest/letters.py`; level 2 shows `CC: parent_email`; level 3 is a parent-meeting notice)
- `rejections.log`, `audit.log` (principal corrections, with who/when/why)
Sorting: always by `student_id`, then `course_id` (stable, deterministic). Floats are never printed; always 2-dp strings from `Decimal`.

---

## 11. Test strategy

**Rule: at least one test per rule ID, plus every named edge case.** `pytest` runs everything with a single command from the repo root (`pytest -q`).

| Rule | Minimum tests |
|---|---|
| BR-01 | holiday ignored; working Saturday uses replaced timetable; lab = 2; unmarked period not counted |
| BR-02 | 10 min late = present; 11 = absent; OD with / without approval for that date |
| BR-03 | admission mid-semester; lateral day 30 (admission window) vs day 31 (semester start) |
| BR-04 | within 7 days vs day 8; missing cert; cap 15% reached; fractional cap; overlap with holiday/working Saturday |
| BR-05 | 21st duty day gets no credit (across courses); 10% per-course cap; sports OD with approval is capped, not double-counted |
| BR-06 | placement uncapped final-year on drive date; non-final-year rejected; bereavement 5 days, second one rejected, filed day 4 rejected |
| BR-07 | Example A both orders; rounding half-up |
| BR-08 | 75.00 eligible vs 74.99 not; overall < 75 with all courses >= 75 |
| BR-09 | band boundaries 70.00/69.99/65.00/64.99; third condonable detained; **three detained after two condoned**; fees |
| BR-10 | W1 at 79.99, W2 at 74.99, 80.00 none; once per level; third month parent meeting; replay independence |
| BR-11 | streak day 2 = Rs 0, day 3 = Rs 100; cap Rs 2000; holiday interruption; Sunday in the middle; approved leave breaks streak; present in one period = not a full-day absence |
| BR-03 (extra) | late joiner with no records before admission: those slots ignored; missing record after admission = absent |
| States | 1 detained course = NOT_ELIGIBLE (not semester detained); 3 detained = SEMESTER_DETAINED; CORRECT before vs after freeze |
| BR-12 | application on freeze date accepted; day after rejected; post-freeze correction without principal rejected |

Also: integration test on sample data (golden expected files), determinism test (run twice, byte-identical), idempotent-replay test (RUN_WARNINGS order independence), malformed command tests, unknown id tests.

---

## 12. Bonus features (optional viva credit)

1. **`PERIODS_NEEDED`**: smallest `n` such that `(A+n)/(C+n)` rounds to >= 75.00. Closed form on raw ratio: `n = max(0, 3C - 4A)`; because the rule compares the **rounded** value, verify by a small loop starting at the closed-form answer and walking down while the rounded value still passes. Assumes future classes are 1-period and attended.
2. **`FLAG_BIOMETRIC`**: for each working day, list biometric IN/OUT punches for students who have **no attendance record** (any period) that day, or whose punch window covers a period the faculty left unmarked. Output `biometric_flags_<asof>.csv`.

---

## 13. Open questions / assumptions (raise on the assignment thread, then log in DECISIONS.md)

Defaults below are what the code does until 10 SECONDS answers. Each is a single config flag or function.

| ID | Ambiguity | Default |
|---|---|---|
| Q-01 | Does a holiday **break** an absence streak, or is it neutral? | Breaks (reads "interrupting" literally); `HOLIDAY_BREAKS_STREAK=True`. |
| Q-02 | Fractional medical cap (7.5)? | Floor to whole periods. |
| Q-03 | Lateral "day 30/31": counted from admission date, evaluated against as-of date? | Day = days since admission + 1; <= 30 counts from admission, > 30 from semester start. |
| Q-04 | Which two courses get condoned when 3 apply? | First two applications in command order; the rest detained. |
| Q-05 | Overall % = pooled (sum attended / sum conducted) or mean of course %? | Pooled. |
| Q-06 | Is bereavement credit "present"? Does it use duty caps? | Present-credit, outside the 20-day/10% duty caps. |
| Q-07 | "Third month below 75" cumulative or consecutive? Cut-off date = month end? | Cumulative within semester; cut-off = last day of month. |
| Q-08 | Overall < 75 with all courses >= 75 (or after condonation): eligible? | Not eligible (overall must be >= 75). |
| Q-09 | Application filed **on** the freeze date? | Accepted (freeze applies to "later"). |
| Q-10 | Fee shown when student is semester-detained after condoning two? | Fees reported for accepted condonations. |
| Q-11 | Compare the rounded or raw percentage to the 75 threshold? | Rounded 2-dp value. |
| Q-12 | Medical periods when student was marked present in the window? Which periods are removed first if over cap? | Absent periods removed first, chronological. |
| Q-13 | "Within 7 days of returning": return date = `to + 1`; deadline inclusive? | Filed <= return_date + 7 days. |
| Q-14 | Are applications auto-approved if valid, or is there a separate approval command? | Auto-approved if validation passes. |
| Q-15 | Does a Sunday / non-working Saturday between two absent days break the absence streak? | No (neutral); `SUNDAY_BREAKS_STREAK=False`. Only declared holidays break it (Q-01). |
| Q-16 | If overall drops straight below 75 at the first cut-off, is W1 also issued, or only W2? | Only W2 is issued; W1 is marked as passed so it is never issued later. |
| Q-17 | Which OD types count under BR-02 (plain approval) vs duty caps (BR-05/06)? | SPORTS/NCC/NSS/PLACEMENT go through duty caps; any other approved OD is plain present. |
| Q-18 | Is "conducted" decided per section (any faculty record for the slot) or per student record? | Per section; a missing student record in a conducted slot = absent. |

---

## 14. Decision log (DECISIONS.md: 10-20 one-liners, started Week 1)

Format: `D-NN | date | decision | reason`. Seed entries:
- D-01 Python 3.10+ chosen: fastest to build/change in the viva, strong stdlib (`csv`, `decimal`, `dataclasses`), pytest.
- D-02 Medical cap uses integer floor: avoids float error; fractional cap cannot remove a partial period.
- D-03 All percentages via `Decimal` ROUND_HALF_UP: exact match with expected output files.
- D-04 Pure `compute(state, as_of)`: any date is reproducible, no stored flags.
- D-05 Warnings via replay of cut-offs: "once per semester" independent of run order.
- D-06 Commands appended to a ledger, never mutating attendance: audit + undo-free.
- D-07 Thresholds in `config/rules.py`: live rule changes in the viva are one edit.
- D-08 Formats isolated in `ingest/`: sample file schemas arrive in Week 2.
- D-09 Compare rounded percentages: matches the 75.00 vs 74.99 requirement.
- D-10 Bad command lines are logged and skipped, never crash the run.
- D-11 Conducted is class-level (any faculty mark for the section slot): otherwise admission-date rules (BR-03) have no effect.
- D-12 Duty-type ODs are credited only through the duty caps: counting them in BR-02 would bypass the 10%/20-day caps.
- D-13 The 20-day duty pool is chosen once per semester before per-course work: the cap is shared across courses.
- D-14 Package named `ingest/`, not `io/`: avoids shadowing Python's standard `io` module.
- D-15 Course detention (NOT_ELIGIBLE) is a separate state from SEMESTER_DETAINED (>= 3 courses).

---

## 15. Build plan by week

- **Week 1 (design only):** this doc -> design PDF with class diagram + state diagram, BR-01..BR-12 reviewed, questions Q-01..Q-14 sent on the thread, DECISIONS.md started, test list per rule.
- **Week 2:** repo `CS-052-PS-068`, `domain/`, `ingest/`, `calendar_svc`, `counting`, BR-01/02/03 + BR-07/08 end to end on sample data; unit tests; reply with link; **all three commit**.
- **Week 3:** leave (BR-04/05/06), condonation (BR-09), warnings (BR-10), fines (BR-11), freeze (BR-12); every edge case; golden tests against the shared expected outputs (two sections, three monthly warning runs).
- **Week 4:** hidden-test hardening, bonus features, README, final design PDF, decision log, 5-min demo (main flow + 2 edge cases, e.g. 75.00 vs 74.99 and medical-before-duty), submit with subject `CS-052 – Final Submission`, then viva prep (each member can explain and edit their modules).

## 16. CLI contract

```
python -m attendance_engine --data data/ --commands commands.txt --out output/ [--asof 2026-10-31]
pytest -q          # single-command test suite
```
Exit code 0 even if some commands are rejected (rejections are normal output); non-zero only for unreadable input files.

## 17. Risks

1. Hidden tests reward exact rule interpretation, so ask the Q-list early and keep defaults in config flags.
2. Formats unknown until Week 2, so keep `ingest/` thin and swappable.
3. Individual viva with live edit: code must be small, named by rule ID, and understood by the person who owns it.
4. Similarity check (< 40%): write your own structure and naming; do not reuse another team's code or share yours.

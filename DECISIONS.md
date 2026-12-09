# Decision Log

Format: `D-NN | date | decision | reason`

- D-01 | 2026-11-25 | Python 3.10+, stdlib + pytest | Fast to build and change live in the viva; `csv`, `decimal`, `dataclasses` cover the needs.
- D-02 | 2026-11-25 | Medical cap uses integer floor | Avoids float error; a partial period cannot be removed.
- D-03 | 2026-11-25 | Percentages via `Decimal` ROUND_HALF_UP, 2 dp | Exact match with expected output files.
- D-04 | 2026-11-25 | Pure `compute(state, as_of)` | Any date is reproducible; no stored flags.
- D-05 | 2026-11-25 | Warnings via replay of cut-offs | "Once per semester" holds regardless of run order.
- D-06 | 2026-11-25 | Commands appended to a ledger, never mutating attendance | Auditable; no undo needed.
- D-07 | 2026-11-25 | Thresholds in `config/rules.py` | A live rule change is one edit.
- D-08 | 2026-11-25 | Formats isolated in `ingest/` | Real sample schemas arrive in Week 2.
- D-09 | 2026-11-25 | Compare rounded percentages to thresholds | Matches the 75.00 vs 74.99 requirement.
- D-10 | 2026-11-25 | Bad command lines are logged and skipped | A run never crashes on input errors.
- D-11 | 2026-11-25 | "Conducted" is class-level (any faculty mark for the section slot) | Otherwise BR-03 admission windows have no effect.
- D-12 | 2026-11-25 | Duty-type ODs credited only through duty caps | Counting them in BR-02 would bypass the 10%/20-day caps.
- D-13 | 2026-11-25 | 20-day duty pool chosen once per semester, before per-course work | The cap is shared across courses.
- D-14 | 2026-11-25 | Package named `ingest/`, not `io/` | Avoids shadowing the stdlib `io` module.
- D-15 | 2026-11-25 | NOT_ELIGIBLE (course detention) is separate from SEMESTER_DETAINED (>= 3 courses) | They are different outcomes.
- D-16 | 2026-12-09 | Duty-type ODs count as absent until BR-05/06 credit them | Keeps the duty caps effective (D-12); known gap, so eligibility is understated for duty-heavy students.
- D-17 | 2026-12-09 | Third condonation request is logged E-CONDONE-MAX but kept in the ledger | Diagram B / Example D need that course to end DETAINED.
- D-18 | 2026-12-09 | Unimplemented commands are logged `SKIPPED`, not given an error code | The §8 code list is fixed; a skip is not a rejection of the input.
- D-19 | 2026-12-09 | A corrected `L` status counts as within the late grace | The CORRECT command carries no minutes; flagged as an open question for 10 SECONDS.
- D-20 | 2026-12-09 | Shortage `periods_short` = extra attended periods needed on the CURRENT conducted count | Differs from `PERIODS_NEEDED`, which assumes future classes are held and attended.
- D-21 | 2026-12-09 | FLAG_BIOMETRIC flags only punches on days with no attendance row; the "unmarked period inside a punch window" clause is not implemented | Period start/end times are not in any input file.
- D-22 | 2026-12-09 | Duty credit needs an accepted APPLY_DUTY; approval rows alone do nothing | Applications are the ledger events the calculator replays (D-06); an OD mark is never credited by itself (D-12).
- D-23 | 2026-12-09 | Bereavement "within 3 days" is measured from the first bereavement day | The spec does not say from what; day 3 is accepted, day 4 is E-LATE-BRV.

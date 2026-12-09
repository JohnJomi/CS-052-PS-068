# CS-052-PS-068: Student Attendance & Condonation / Eligibility Engine

Command-file-driven Python backend. See `docs/architecture.md` for the full design.

## Run

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python pytest   # one-time
.venv/bin/python -m pytest                                                        # all tests
PYTHONPATH=src:. .venv/bin/python -m attendance_engine \
    --data tests/fixtures/data --commands tests/fixtures/commands.txt --out output/
```

Writes `output/eligibility_<asof>.csv` and `output/rejections.log`. Exit code is 0 even when
commands are rejected; non-zero only for unreadable input files.

## Status

Implemented: calendar (BR-01, BR-12 freeze date), counting (BR-01/02/03), eligibility
(BR-07/08/09), commands `APPLY_CONDONATION` and `REPORT_ELIGIBILITY`.
Not yet implemented (logged as `SKIPPED`): leave BR-04/05/06, warnings BR-10, fines BR-11,
corrections, register/shortage reports, bonus features. `fine` is always 0 for now.

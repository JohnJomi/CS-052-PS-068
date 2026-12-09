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

All commands in `docs/architecture.md` §5 and all rules BR-01..BR-12 are implemented, with tests
(`pytest` runs everything). Outputs written to `--out`:

| File | From |
|---|---|
| `eligibility_<asof>.csv` | `REPORT_ELIGIBILITY` (course rows + OVERALL row with fee and fine) |
| `register_<section>_<asof>.csv` | `REPORT_REGISTER` |
| `shortage_<asof>.csv` | `REPORT_SHORTAGE` |
| `letters/<student>_<level>_<cutoff>.txt` | `RUN_WARNINGS` |
| `periods_needed_<asof>.csv`, `biometric_flags_<asof>.csv` | bonus `PERIODS_NEEDED`, `FLAG_BIOMETRIC` |
| `rejections.log`, `audit.log` | rejected commands; every accepted correction |

File formats in `docs/architecture.md` §4/§5/§10 are still ASSUMED until 10 SECONDS shares samples;
all of that knowledge lives in `ingest/` and `reports/`.

# KHub Cross-Section Engagement Analytics Module — MIT 103 Prototype

**Project:** KHub Cross-Section Engagement Analytics Module for Philippine Science High School – Bicol Region Campus (PSHS-BRC)  
**Student:** Roffe R. Fajardo  
**Primary demonstrator:** FR-09 — consolidated cross-section engagement summary  
**Status:** Educational prototype; synthetic data only; **not integrated with production KHub/Moodle**.

## What this prototype does

1. **Authentication and course scope (FR-01, FR-02, FR-03):** A teacher may select only the course-sections assigned to the account; an out-of-scope request is rejected.
2. **Report input and validation (FR-04, FR-05):** Choose section(s), reporting dates (maximum 365 days) and one of four permitted follow-up filters.
3. **Consolidation and filtering (FR-09, FR-11, FR-12):** Read source records, compute recorded view/submission/completion summaries, and list matching observations **for human review only**.
4. **Storage and retrieval:** Save the report snapshot to SQLite, return a report ID, and reopen it later from the Saved Reports list. Source activity records are unchanged.
5. **Admin-only dashboard:** Shows module status and aggregate audit/report counts, not teacher reports.

### End-to-end route

`POST /reports` → authenticated teacher + CSRF token → authorized sections, dates, filter validation → `compute_report` → SQLite `saved_reports` and `audit_events` → `GET /reports/{id}` → rendered summary and follow-up list.

### Requirements and limitations

- Python **3.10 or newer** with `pip`.
- The *first run* creates `instance/khub_demo.sqlite3` and **synthetic records only**. No database file is committed to GitHub.
- It does **not** connect to production KHub and is not authorized for live PSHS learner data.
- Demo passwords and local-cookie configuration are for **localhost only**; not suitable for a public internet deployment.
- Saving analytics snapshots is an additional prototype persistence feature, recorded in a new logical store (D3) rather than changing the existing KHub source records.
- Three real usability participants must still be tested; automated tests do **not** replace those sessions.

## Install and run (Windows PowerShell, macOS, Linux)

Open a terminal in the `final-prototype` folder.

```shell
python -m venv .venv
```

Activate the environment (optional, but recommended):

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```shell
source .venv/bin/activate
```

Then:

```shell
python -m pip install -r requirements.txt
python run.py
```

Visit **http://127.0.0.1:8000**. On Windows, `py` may be used instead of `python` if needed. Press **Ctrl+C** to stop.

## Test accounts (synthetic demonstration only)

| Role | Username | Password | Authorized sections |
|---|---|---|---|
| Teacher A | `teacher1` | `KHubDemo!2026` | CS7-A, CS7-B, CS8-A, CS8-B |
| Teacher B | `teacher2` | `KHubDemo!2026` | CS9-A, CS9-B |
| Administrator | `admin` | `KHubAdmin!2026` | Module status (not teacher report data) |

**Never reuse these passwords for a deployed system.**

## Demonstrate persistence

1. Sign in as Teacher A. Select **CS7-A** and **CS7-B**, keep the default 30-day period, and choose a follow-up filter.
2. Click **Generate and save report**. Observe the saved report's ID and output.
3. Click **Back to reports** and re-open the report from the **Saved reports** table.
4. Stop the server (Ctrl+C) and restart with `python run.py`.
5. Sign in again and reopen the **same report ID**. The snapshot is persisted in `instance/khub_demo.sqlite3`.
6. Sign in as Teacher B and verify Teacher A's report is inaccessible; Teacher B's authorized sections differ.

## Run automated tests and local NFR benchmark

```shell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python benchmark.py
```

The benchmark makes 60 **local in-process** report-save requests and calculates p50/p95 latency against a **provisional 2,000-ms p95 threshold**. It does not measure public-server, production LMS, or network latency.

## Source structure

- `app.py` — FastAPI routes, validation, calculations and SQLite database
- `run.py` — localhost server launcher
- `templates/` — HTML screens
- `tests/` — automated functional checks
- `benchmark.py` — reproducible local latency measurement
- `instance/` — locally generated SQLite database (ignored by Git)

## Troubleshooting

- **`python` command not found:** install Python 3.10+ and select **Add Python to PATH**; Windows may use `py`.
- **Port 8000 busy:** stop the other process using the port, or set `PORT` in the terminal (e.g. PowerShell `$env:PORT=8001; python run.py`).
- **No results for a reporting period:** source demo events are seeded relative to the date of the first run. Select a date range covering those events or reset demo data intentionally.
- **Reset demo data (deletes saved reports):** stop the server, then delete `instance/khub_demo.sqlite3`; it will be recreated when the app starts.

## Integrity note

There is no import from KHub's production database. This educational prototype only seeds fabricated section codes and learner IDs (`SIM-xxx`). The provided usability worksheet must be filled with **actual** volunteer testing observations, not invented findings.

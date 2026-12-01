# Sajawal HostelFlow

A complete hostel management system in **Python + Flet + SQLite**, by Sajawal
(sajjokhan503@gmail.com). Currency: Pakistani Rupees (PKR).

## Features (all implemented and tested)

- Dashboard: members, expenses, collected, pending, hostel wallet, recent activity
- Member management: add/edit/search/filter, activate/deactivate, profiles
- Expense management: equal and custom splits, categories, dates, descriptions
- **Flexible payer allocation**: the member responsible for a share and the
  member who actually paid are recorded separately; one member may pay for
  several members, and several members may contribute to one share
- **Dual wallets**: a personal wallet per member + one common hostel wallet,
  with atomic transfers (personal↔hostel, personal↔personal), full history
  and duplicate-reference prevention
- **Payments**: Cash, JazzCash, Easypaisa; a reference number never means
  money was received — every payment needs manual admin verification
- **Reports**: monthly and outstanding-dues reports, CSV and PDF export
- **AI assistant (read-only)**: answers only from real database records;
  cannot move money, approve payments, or change records
- SQLite database with foreign keys, indexes, audit logs, backup/restore
- Settings: backup, demo data, clear-all-data

## Run

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m hostelflow.app
```

## Tests

```bash
.venv/bin/python -m pytest tests/ -v
```

14 tests, all passing (2026-11-30). A test is only marked passed if it
actually ran and passed.

## Project layout

```
hostelflow/
  config.py       settings + .env support (no hard-coded secrets)
  database.py     SQLite schema, init, backup/restore
  services.py     business logic (members, expenses, wallets, payments)
  ai_assistant.py read-only assistant, answers from real records
  reports.py      CSV + PDF report generation
  app.py          Flet frontend (dashboard, members, expenses, wallets,
                  payments, AI assistant, reports, settings)
tests/
  test_core.py    14 tests for database, services, AI, reports, backup
```

## Notes

- All money is whole PKR (integer). Splits use round-half-up to match the
  original app.
- A member with financial history cannot be deleted (deactivate instead);
  past records are protected.
- Android APK: Flet can build an APK (`flet build apk`) but it needs the
  Android SDK and a full Flutter toolchain; it was not built in this
  environment. The desktop/web app above is the working deliverable.

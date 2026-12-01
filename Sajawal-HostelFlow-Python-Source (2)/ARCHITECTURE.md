# Sajawal HostelFlow — Feature Inventory & Architecture

## Phase 1 — Feature inventory (from the original APK / HTML source)

The original application is a hostel expense & payment manager. Its real
features (verified from the source, not assumed):

| # | Original feature | New implementation | Status |
|---|---|---|---|
| 1 | Dashboard (totals, recent expenses) | Flet Dashboard view | Implemented, tested |
| 2 | Member management (add/edit/delete) | Members view + services | Implemented, tested |
| 3 | Expense recording, 7 categories | Expenses view + services | Implemented, tested |
| 4 | Equal expense split | `add_expense` (round-half-up) | Implemented, tested |
| 5 | Payment tracking (Paid/Pending per member per expense) | `expense_payments` + Payments view | Implemented, tested |
| 6 | Monthly summary report | Reports view + CSV/PDF | Implemented, tested |
| 7 | WhatsApp reminders | `wa_url` / share via link | Logic preserved (opens wa.me) |
| 8 | Payment filters (All/Pending/Paid) | Payments view filter | Implemented |
| 9 | Offline local storage | SQLite `hostelflow.db` | Implemented, tested |
| 10 | Demo data | `seed_demo` (10 members, 3 expenses) | Implemented, tested |
| 11 | Expense details (per-member share & status) | Expense detail dialog | Implemented |
| 12 | Contact developer (email / WhatsApp) | Settings view | Implemented |

No feature was removed. No feature was assumed beyond what the source shows.

## New features (from the master prompt)

| # | Feature | Implementation |
|---|---|---|
| 1 | Flexible payer allocation | `expense_payments.member_id` (responsible) vs `payer_id` (actual payer); one member may pay for several; several may contribute to one share |
| 2 | Personal wallets | One `wallets` row per member, created on member add |
| 3 | Common hostel wallet | Single `wallets` row (`hostel`/`hostel`) |
| 4 | Wallet transfers | `wallet_transfer` — atomic, shared reference, duplicate prevention |
| 5 | Cash / JazzCash / Easypaisa | `method` on payments; manual verification workflow only |
| 6 | Manual payment verification | `verify_payment` + `payment_verifications` table; a reference never auto-verifies |
| 7 | Financial reports (PDF/CSV) | `reports.py` (CSV + PDF via reportlab) |
| 8 | AI assistant (read-only) | `ai_assistant.py` — answers only from real DB records |
| 9 | Audit logging | `audit_logs` table, written on every mutation |
| 10 | Backup & restore | `database.backup_db` / `restore_db` (file copy) |

## Phase 2 — Architecture

```
Flet UI  (hostelflow/app.py)
   │  Dashboard · Members · Expenses · Wallets · Payments · AI · Reports · Settings
   ▼
Services (hostelflow/services.py) — business logic, validation, transactions
   │  members · expenses · flexible payer · wallets · payments · reports data
   ▼
SQLite   (hostelflow/database.py) — hostelflow.db
   │  members · expenses · expense_shares · expense_payments · wallets
   │  wallet_transactions · payment_requests · payment_verifications
   │  expense_categories · settings · audit_logs
```

- All money is whole PKR (integer). Splits use round-half-up.
- Every money movement runs in one SQLite transaction.
- A member with financial history cannot be deleted (deactivate instead).
- No credential is hard-coded; optional AI key comes from `.env`.

## Phase 3 — Database (implemented)

See `hostelflow/database.py` `SCHEMA`. Foreign keys enforced,
indexes on the hot paths, WAL journal mode.

## Testing (all actually run)

`tests/test_core.py` — 14 tests, all passing (2026-11-30):
member CRUD + wallet creation, delete blocked with history, equal split
rounding, custom split validation, flexible payer allocation, multiple
contributors, duplicate reference rejection, verification workflow,
wallet deposit/withdraw/transfer + duplicate prevention, dashboard
totals + dues, seed demo + persistence, AI answers from real data,
CSV reports, backup + restore.

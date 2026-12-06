# Monitoring and security changes (migration 002)

This document covers the six requested feature areas, the decisions taken where
the request met the existing system, and the checks that were run.

## 1. Short assessment of the codebase and database

- Python desktop client (CustomTkinter) that connects straight to Supabase
  Postgres with `psycopg2`, using `SUPABASE_DB_URL` from `.env`. There is no web
  backend and no Supabase Auth session.
- One database connection is shared by every screen (`database/connection.py`);
  multi-statement financial actions use `run_transaction`.
- Screens are mixins combined in `ui/app.py`; each screen owns its SQL. Shared
  form, table and dialog helpers live in `ui/widgets/components.py` and
  `ui/dialogs.py`.
- Tables in use: `users`, `events`, `budgets`, `categories`, `allocations`,
  `expenses`, `budget_requests`, `liquidations`, `calendar_events`,
  `audit_logs`, `audit_trail`, `password_reset_codes`.
- Row Level Security was already **enabled with no policies** on all existing
  tables. The application's database role owns the tables, so RLS does not
  restrict it; Supabase's `anon`/`authenticated` API roles can read nothing.
- There is no storage bucket, no per-request session variable, and no way for
  the client to identify itself to Postgres as a particular user.

## 2. Implementation plan (phases as delivered)

1. Additive SQL migration (`docs/migrations/002_monitoring_security.sql`),
   rerunnable, with triggers for the rules that must hold even if a screen is
   bypassed.
2. Shared logic modules: `core/finance.py` (utilization), `core/attachments.py`
   (file validation and private storage), `core/login_guard.py` (lockout).
3. Budget Planning: funding source + reference, admin manager, utilization.
4. Dashboard: utilization KPIs, threshold alerts, liquidation reminders.
5. Expenses and Liquidations: attachments window; liquidation deadlines,
   derived overdue, mandatory rejection reason, resubmission, history.
6. Security wiring: no self-approval, mandatory rejection reasons, failed-login
   lockout, idle session timeout, append-only audit.
7. Reports, Transparency View, README and this document.

## 3. Affected files

| File | Change |
| --- | --- |
| `docs/migrations/002_monitoring_security.sql` | New additive migration, triggers, RLS |
| `core/finance.py` | New: Decimal totals, utilization, 75/90/100 thresholds |
| `core/attachments.py` | New: type/size validation, private storage, open/save |
| `core/login_guard.py` | New: DB-backed failed-login lockout |
| `ui/widgets/attachments_ui.py` | New: shared receipts window (add/open/save/delete) |
| `ui/app.py` | Attachments mixin; session idle tracking and timeout |
| `ui/views/authentication.py` | Lockout checks, session start/stop |
| `ui/views/budget_planning.py` | Funding source + manager, utilization cards and column |
| `ui/dialogs.py` | Budget edit: funding source and reference |
| `ui/views/budget_requests.py` | Self-approval ban, no auto-approval, required rejection reason |
| `ui/views/expenses.py` | Docs action on each expense |
| `ui/views/liquidations.py` | Deadline, Overdue, Under Review, rejection reason, resubmission, history, documents, request link |
| `ui/views/dashboard.py` | Utilization KPIs, threshold alerts, liquidation reminders |
| `ui/views/transparency.py` | Funding source column, note that receipts are private |
| `ui/views/reports.py` | Funding source column in the Budget Report |
| `ui/widgets/components.py` | `page_header` accepts several buttons |
| `database/connection.py` | Startup check includes the four new tables |
| `README.md` | Feature, role and setup notes |

## 4. Database changes

Additive only; nothing is dropped, renamed or rewritten, and the migration can
be run repeatedly.

- New table `funding_sources` (`name`, `is_active`) and two nullable columns on
  `budgets`: `funding_source_id`, `funding_reference`.
- New table `attachments`: file name, MIME type, size, bytes, linked to exactly
  one expense or liquidation, uploader and timestamp, with a one-parent CHECK,
  a 5 MB size CHECK and a MIME CHECK.
- `liquidations` gains `due_date`, `rejection_reason`, `budget_request_id`,
  `resubmission_of`, `submission_count`.
- New table `liquidation_history` (append-only review/resubmission trail).
- New table `login_attempts` for lockout.
- Triggers:
  - `audit_logs` refuses UPDATE and DELETE (the screenshot-only legacy
    `audit_trail` table is not guarded: nothing writes it, and its
    `ON DELETE SET NULL` reference to `users` would otherwise break account
    deletion).
  - `budget_requests` refuse a decision where requester = reviewer and a
    rejection with an empty reason.
  - `liquidations` refuse a review without a reviewer, a rejection without a
    reason, and copy every status change into `liquidation_history`.
- `NOT VALID` CHECK constraints keep new money values positive without
  rejecting legacy rows.
- RLS enabled on the four new tables and all privileges revoked from `anon`
  and `authenticated` when those roles exist.

## 5. Decisions where the request met the existing system

1. **Admin auto-approval removed.** The previous version approved an Admin's own
   request automatically. The new requirement says a requester can never approve
   their own request, so every request now waits in the Approval Workflow and is
   decided by a different administrator. The rule is enforced in the screen and
   by a database trigger. Consequence: a school with exactly one administrator
   cannot approve that administrator's own requests until a second
   administrator exists.
2. **Liquidation status names.** Existing records use `Pending`, `Released` and
   `Rejected`. `Released` is this system's approved state, so it is kept;
   `Under Review` is added, and `Overdue` is derived from `due_date` (open and
   past the deadline) instead of stored. Nothing had to be migrated, and no
   existing filter or report changed meaning.
3. **Receipts are stored in Postgres, not Supabase Storage.** A Storage bucket
   is normally reached with the service-role key, which must never ship inside a
   desktop application, and Storage policies cannot identify a user because this
   app has no Supabase Auth session. Instead the files live in `attachments`
   (bytea) with RLS on and no policy for the API roles, so only the
   application's own database connection can read them. Document Viewer is the
   operating system's default application on a temporary copy.
4. **Organization scope.** FundTrack is a single-school system: every record
   belongs to the one organization. Access is enforced by role, not by a tenant
   column, because no such column exists and adding one would change every
   screen's queries.
5. **Money maths.** `core/finance.py` uses `Decimal` rounded to centavos for
   totals, so the dashboard, planning screen and reports cannot drift apart by
   float rounding. Expenses remain the single source of spending; liquidations
   are proof documents and are not counted twice.

## 6. Configuration

- Run `docs/migrations/002_monitoring_security.sql` once in the Supabase SQL
  editor. Re-running it is safe (verified: two consecutive runs).
- Optional environment values in `.env`:
  `FUNDTRACK_WARNING_PERCENT` (default 75), `FUNDTRACK_CRITICAL_PERCENT`
  (default 90), `FUNDTRACK_FULL_PERCENT` (default 100). Values outside 1-200
  are ignored and the default is used.
- Funding sources start empty by design: an administrator adds the sources the
  school actually receives from **Budget Planning → Funding Sources**.
- Session idle timeout is 30 minutes (`FundTrack.SESSION_IDLE_MINUTES`).
- Lockout: 5 failed attempts in 15 minutes locks that username for 15 minutes.

## 7. How each improvement works

- **Funding source**: chosen on the New Budget Plan form (and editable later),
  stored on the plan, shown in the plan table, the plan detail, the Transparency
  breakdown and the Budget Report. An administrator manages the option list;
  turning a source off stops offering it but leaves existing plans untouched.
  The screen states that FundTrack records a declaration and never claims to
  receive money from the provider.
- **Utilization monitoring**: dashboard and Budget Planning show total budget,
  allocated, recorded expenses, remaining and utilization percentage. Thresholds
  colour the figures and add alerts at 75%, 90% and 100%. Per-plan utilization
  appears in the plan table and drives per-plan alerts. Expense entry, editing
  and liquidation booking still refuse an amount beyond the available balance.
- **Attachments**: `Docs` on an expense or liquidation opens a window listing the
  files, adding a new one through a file picker, opening a copy, saving a copy
  and deleting. Extensions are checked against MIME type and the file's first
  bytes; size is capped at 5 MB. Uploads and deletions are audited. The
  Transparency View never queries this table.
- **Access control**: role checks remain in the screens, and the rules that
  must not be bypassable are also database triggers (self-approval, rejection
  reasons, audit immutability). Passwords stay scrypt-hashed; reset codes stay
  hashed, single-use and expiring. Failed logins are counted in the database;
  sessions end after 30 idle minutes.
- **Liquidation monitoring**: each record carries a deadline; open records past
  it display as Overdue and the dashboard lists overdue and due-within-7-days
  items. Review can move Pending → Under Review → Released, or Rejected with a
  mandatory reason. A rejected record can be resubmitted, creating a new Pending
  record linked to the old one; the rejected record, its reason and every review
  step stay in `liquidation_history`. Details show the supporting expense, how
  much of it is documented, and what is still unliquidated.
- **Audit trail**: creations, updates, deletions, approvals, rejections,
  document uploads/deletions, liquidation reviews and permission changes are
  written to `audit_logs` with actor, action, record, timestamp and old/new
  values. The table now refuses UPDATE and DELETE, so history cannot be rewritten
  even outside the application.

## 8. Review pass (runtime safety and simplification)

- Nothing in the application deletes or updates audit rows; the Audit Trail
  screen only reads them and `database/audit.py` only inserts.
- The append-only trigger on the legacy `audit_trail` table was removed. Its
  `user_id` is `ON DELETE SET NULL`, so the trigger would have made deleting a
  user fail; no code writes that table. `audit_logs`, the live table, stays
  guarded.
- Root click/key activity is bound once when the window is built instead of on
  every successful sign-in, which previously stacked duplicate handlers.
- Attachment counts are fetched once per table page (`attachments.counts`,
  `WHERE ... = ANY(%s) GROUP BY ...`) instead of one `COUNT` per row; the single
  remaining per-record call is the one in the liquidation detail view.
- Removed unused code found in review: `finance.over_budget`,
  `finance.total`, two never-read summary keys, a dead `try/except` around a
  function that cannot raise, an unused `refresh` parameter, and a duplicated
  "no funding source" string.
- The dashboard's per-plan alert query now filters and limits in SQL instead of
  loading every budget plan to filter in Python.
- Audit Trail filters now cover the new actions: record type **Funding Sources**
  and activity **Uploaded** (document uploads, logged against Expenses or
  Liquidations). Uploaded rows are summarised like creations in the Changes
  column, and the PDF/Excel export uses the same filters.
- The Documents window now reports a failed lookup. `attachments.listing` raises
  the database error instead of returning an empty list, and the window shows a
  red "documents could not be loaded" message plus the standard database error.

## 9. Testing steps and results

The static checks are part of the package:

```
python -m compileall -q core ui database config main.py
python -m pyflakes core ui database config main.py
```

The database checks were run with a throwaway script against the live project
(the script was removed from the package afterwards). Results:

- Migration applied twice consecutively: both runs succeeded (idempotent),
  4 new tables, 2 new budget columns, 5 new liquidation columns, 4 triggers,
  RLS enabled on the new tables.
- 48/48 verification checks passed, covering:
  - utilization maths and thresholds, Decimal cent-exactness;
  - PDF/PNG/JPG accepted, renamed executable refused, disallowed extension
    refused, empty file refused, over-5 MB refused, missing file refused;
  - attachment MIME, size and one-parent constraints;
  - audit rows cannot be updated or deleted;
  - a request cannot be approved by its requester and a rejection needs a
    reason;
  - a liquidation rejection needs a reviewer and a reason, and a status change
    writes history;
  - lockout after five failures and clearing after a successful sign-in;
  - every new screen query executes against the live schema (budget list and
    detail, transparency breakdown, report rows, dashboard utilization and
    liquidation reminders, liquidation list and detail, request options,
    attachment listing, history, audit reads);
  - funding source create and duplicate rejection, liquidation deadline storage.
- A second review pass added 15 more checks: audit_logs still refuses UPDATE and
  DELETE; deleting a user that has `audit_trail` rows works (that legacy table is
  no longer guarded); the batched attachment-count query returns the right shape
  for expenses and liquidations; the threshold-filtered dashboard query only
  returns plans at or above the warning level; the sign-in screen no longer binds
  root events.
- `compileall` clean; `pyflakes` clean.

Limitations of this verification:

- No Tk display was available, so the windows were **not rendered**: layout,
  colours and button spacing of the new dialogs were not visually checked.
  Run `python main.py` and open Budget Planning, an expense's Docs window, a
  liquidation and the dashboard to confirm appearance.
- Attachments were validated against the schema, but no real file was uploaded
  through the UI, since that requires the display.
- No real budget request or liquidation was approved/rejected end to end; the
  rules were exercised directly at the database level instead.

## Login screen and sign-up input update

Files changed: `ui/views/authentication.py`, `core/security.py`,
`config/preferences.py` (new), `.gitignore`.

- Login card rebuilt: the MPC logo, "FundTrack" and the school name are centered
  in that order, the subtitle now reads "Log in to the school budget monitoring
  system.", "Remember me" and "Forgot password?" share one row, the account and
  terms lines are centered, and the copyright line is gone. The card no longer
  has a fixed height, so its content cannot be clipped.
- "Log in" shows "Logging in…", is disabled while a request runs, and a guard
  drops repeated clicks/Enter presses.
- Remember me stores only the email or username in `.fundtrack_prefs.json`
  (git-ignored) and prefills it; unticking the box forgets the saved value
  immediately, and the file is read only once per lookup. Signing in checks the
  password directly against
  the `users` table and issues no session token, so there is nothing safe to
  restore and the checkbox cannot keep the user signed in; no password, hash or
  token is written anywhere. This is a documented limitation, not a simulated
  feature.
- Sign-up filters input at entry time: Full Name and Department keep letters and
  spaces, Email keeps only email characters with live format feedback, and
  Username/Password drop spaces (typing and paste). The same rules are checked
  again before the INSERT, so nothing invalid reaches the database.
- No schema, policy or Supabase configuration changes were needed.

Not verified: no Tk display is available in this environment, so the rebuilt
login screen and the live input filtering were not rendered or typed into.
`compileall` and `pyflakes` are clean, and the filter functions plus the
preference store were exercised directly.

## One password rule everywhere

New passwords now refuse spaces at input time in every screen that sets one:
Create Account, Forgot Password (the new-password step), Settings → Change
Password, the Users screen's Add User form, and the admin's New Password field
when editing a user. The shared field builder (`ui/widgets/components.py`) takes
a `block_spaces` flag, and `password_problem` in `core/security.py` rejects
spaces as a second layer, so the rule cannot drift between screens.

Current-password prompts (login, admin delete confirmation, "confirm your
password" in Settings) are left as they are: an old account whose password
already contains a space must still be able to sign in.

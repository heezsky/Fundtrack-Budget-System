# FundTrack

Budget Monitoring System desktop application for Marikina Polytechnic College. Python 3.12 + CustomTkinter on the desktop, Supabase PostgreSQL for
storage.

## Project layout

```
fundtrack/
├── main.py                     Entry point: verify the schema, open the window
├── requirements.txt
├── .env.example                Template for the Supabase and SMTP settings
├── core/
│   ├── security.py             scrypt password hashing, legacy value upgrade
│   ├── exporting.py            Dependency-free PDF and Excel writers
│   └── errors.py               Database failure logging
├── config/
│   └── theme.py                Navy blue theme, light and dark appearance
├── database/
│   ├── connection.py           Shared connection, query() helper, schema check
│   ├── queries.py              Aggregate SQL shared by several screens
│   ├── audit.py                Audit trail: who changed what, old and new values
├── assets/
│   ├── logo.py                 Embedded college logo
│   └── nav_icons.py            Embedded sidebar icons
└── ui/
    ├── app.py                  FundTrack class: composes views and helpers
    ├── navigation.py           Sidebar highlight, page switching, window sizing
    ├── dialogs.py              Create/edit/delete dialogs for records
    ├── widgets/
    │   ├── components.py       Reusable widgets, money formatting, query()
    │   ├── records.py          Record tables, row actions, detail views
    │   ├── visuals.py          Animations, charts, logo rendering
    │   └── icons.py            Sidebar icon loading
    └── views/
        ├── authentication.py   Login, registration, password reset, logout
        ├── dashboard.py        KPI cards, alerts, events, recent activity
        ├── budget_planning.py  Budget plans per fiscal year
        ├── budget_allocation.py  Allocations across categories
        ├── budget_requests.py  Fund requests per event/category
        ├── approval_workflow.py  Admin queue: approve or reject requests
        ├── expenses.py         Expense records, filters and totals
        ├── liquidations.py     Payouts with OR number and receipt
        ├── reports.py          Financial, expense, budget and event reports
        ├── transparency.py     Public transparency view with activity tabs
        ├── audit_trail.py      Admin-only read-only log, PDF/Excel export
        ├── users.py            User management, roles and account status
        ├── settings.py         Account profile, password, preferences
        └── calendar.py         Calendar events and daily agenda
```

`ui/views` holds one module per page. `ui/widgets` holds the shared pieces those
pages are built from. Everything is composed into a single `FundTrack` class in
`ui/app.py`, so a screen module only adds methods; it never owns a window.

## Workflow

1. **Budget Planning**: an Admin creates a plan (year, category, amount, funding
   source) for an Event / Organization. One plan per event per year. Creating a
   plan that was deleted restores it. Funding sources are managed from the same
   screen.
2. **Budget Allocation**: an Admin gives part of a plan to its event. Status is
   Available, Active, Low Balance (10% or less left) or Fully Spent.
3. **Budget Requests**: users ask for additional funds with a purpose. A new
   request is **Pending**, including an administrator's own request.
4. **Approval Workflow**: a different administrator approves or rejects (nobody
   can decide their own request; the database enforces this too). A rejection
   requires a reason. Approval adds to the allocation. If the plan does not have
   enough left, the confirmation says so and approving raises the plan's total
   by the difference.
5. **Expense Records**: Admin and Staff record expenses, checked against the
   remaining balance. **Docs** on a row attaches a receipt, invoice or other PDF/
   JPG/PNG up to 5 MB.
6. **Liquidations**: Admin and Staff submit the OR number, receipt reference and
   a deadline for an expense; an Admin can move it to Under Review, release it
   or reject it with a reason. Open records past the deadline show as Overdue,
   and a rejected record can be resubmitted with its history preserved. They are
   never counted as extra spend.
7. **Dashboard**, **Reports** and **Transparency View** calculate from saved
   records. Remaining Balance = Allocated Budget - Total Expenses, and budget
   utilization (expenses ÷ total budget) is shown with 75% / 90% / 100%
   warning, critical and fully-utilized indicators.
8. **Audit Trail**: Admin-only history of every change, decision and sign-in.

## Roles

| Action | Admin (Full) | Restricted Admin | Staff | Student |
|---|---|---|---|---|
| View dashboard, records, transparency | Yes | Yes | Yes | Yes |
| Submit budget requests | Yes | Yes | Yes | Yes |
| Record expenses, submit liquidations | Yes | Yes | Yes | No |
| Export reports | Yes | Yes | Yes | No |
| Plans, allocations, approvals, users, audit trail | Yes | Yes | No | No |
| Enable/disable or delete user accounts | Yes | No | No | No |

The two administrator levels share every other permission. Only `Admin` may
deactivate, reactivate or permanently delete an account; `Restricted Admin` gets
the same screens with those controls hidden, and the action handlers in
`ui/dialogs.py` (`set_user_active`, `delete_user`, `edit_user`) reject the
operation as well, so the restriction cannot be bypassed from another screen.
Assign the level with the **Role** field in User Management.

## Funding sources

A budget plan records the declared source of its funds (for example a national
appropriation, a university fund or a grant) plus an optional reference number
or document title. The list starts empty and is managed by an administrator
through **Budget Planning → Funding Sources** (add, rename, turn off). Turning a
source off only stops offering it for new plans; existing plans keep it. The
source appears in the plan table, the plan detail, the Budget Report and the
Transparency breakdown. FundTrack records the declaration; it never claims that
money was received from the provider.

## Receipts and supporting documents

Budget plans, expenses and liquidations accept PDF, JPG, PNG, WEBP and DOCX
files up to 5 MB each. The application checks the extension and file signature
(or the DOCX package contents), so renamed executables are refused. Files are
stored privately in the `attachments` table (Row Level Security on, no policy
for the public API roles) and are never shown in the Transparency View. Uploads
and deletions are written to the audit trail. Run migration
`003_budget_plan_attachments.sql` after migration 002 before using budget-plan
uploads. New Budget Plan asks users to type the Event / Organization name; the
name is matched case-insensitively to an existing event or created if needed.

## Input validation

Username, email and School ID rules live in one place, `core/security.py`, and
are used by Create Account, User Management and Settings:

- **Username** - required, 3-50 characters, letters/numbers/`.`/`-`/`_`, unique
  regardless of capitalization or surrounding spaces.
- **Email** - required, must look like `name@example.com`, unique regardless of
  capitalization.
- **School ID** - required, 2-30 characters of `A-Z`, `0-9` and `-`. Lowercase
  typing is uppercased as it is entered and invalid characters are dropped, so
  the saved value is always uppercase; it is unique and compared ignoring case.
- **Password** - 8-256 characters with at least one uppercase letter, one
  lowercase letter, one number and one special character other than `%`.
  Create Account and Reset Password show a live checklist, and the same rule is
  enforced server-side in `core/password_reset.complete_reset`.

Every "New" form (Budget Planning through Liquidations, plus User Management
and Settings) shows `e.g., ...` placeholders and short helper text. Examples are
placeholders only and are never saved as values.

## Settings security

Editing your own profile in **Settings > Edit Profile** first asks for your
current password and verifies it against your stored hash. A wrong or missing
password cancels the edit and nothing is written. The password itself is never
displayed, logged or stored, and this verification does not change it.

## Notifications

Important actions send email through the existing `SMTP_*` settings in `.env`
(the same account used for password-reset codes); nothing is hard-coded:

| Action | Recipients |
|---|---|
| Budget request submitted | Active administrators |
| Request approved or rejected | The staff member who submitted it |
| Calendar event created, changed or cancelled | Administrators and active Staff |
| Event reminder (the day before) | Administrators and active Staff |
| Account profile or password changed | The account owner |

Mail is sent from a background thread after the database change has committed,
so a delivery failure never undoes or misreports a saved action. Only a
secret-free reason is written to stderr. A desktop client has no scheduler, so
reminders are sent when the application is open (once per event per session).

## Budget request badge

The sidebar shows a red count beside **Budget Requests** for administrators. It
is a `SELECT COUNT(*)` of `status='Pending'` rows, refreshed whenever the page,
the Approval Workflow or the dashboard is opened and after every submit,
approval or rejection. It is hidden when the count is zero.

### Environment

A Staff account created from the sign-up screen starts **Inactive**. An Admin
activates it in **User Management > Edit > Account Status**. Student accounts can
log in immediately.

## Sign-in protection and sessions

Five failed sign-in attempts for the same username within 15 minutes lock that
username for 15 minutes; the count is stored in `login_attempts`, so restarting
the application does not clear it. A successful sign-in clears it. A session
ends automatically after 30 minutes without activity and returns to the sign-in
screen (`FundTrack.SESSION_IDLE_MINUTES` in `ui/app.py`).

## Reports

Periods: All Time, This Year, This Month, Last 30 Days or a custom date range.
Every report shows Total Budget, Total Expenses and Remaining, also in the PDF
and Excel files. Total Expenses counts expenses dated in the period; Remaining
is the allocated budget less all expenses up to the period's end.

## 1. Install

```powershell
python -m pip install -r requirements.txt
```

## 2. Configure Supabase

1. In the Supabase Dashboard open **Connect → Session pooler** and copy the
   PostgreSQL URI (pooler host, port `5432`).
2. Copy `.env.example` to `.env` in this folder.
3. Put the URI in `SUPABASE_DB_URL`, replacing every placeholder.
4. Keep `.env` private: it holds database credentials. It is already ignored by
   git.

## 3. Database

The tables already exist in your Supabase project. Two additive, rerunnable
migrations are kept in `docs/migrations/`:

- `001_password_reset_codes.sql` — the password reset table.
- `002_monitoring_security.sql` — funding sources, expense/liquidation
  attachments, liquidation deadlines/history, login attempts, integrity
  triggers and RLS for the new tables.
- `003_budget_plan_attachments.sql` — adds budget-plan attachments and expands
  the safe file-type allow-list. Run migrations in order in the Supabase SQL
  editor; they are safe to run again.

If you ever connect to a new, empty project, the required tables are `users`,
`events`, `budgets`, `categories`, `allocations`, `expenses`, `calendar_events`,
`audit_logs`, `budget_requests`, `liquidations`, `password_reset_codes`,
`funding_sources`, `attachments`, `liquidation_history` and `login_attempts`.
See `docs/MONITORING_CHANGES.md` for the full list of changes and decisions.

## 4. Run

```powershell
python main.py
```

`main.py` verifies that every required table exists before the window opens, so
a missing schema shows up as a startup message instead of an empty screen.

## How the app talks to Supabase

Every screen reads and writes through `self.query(sql, values, fetch)` in
`ui/widgets/components.py`, which delegates to `database/connection.py`. That
module keeps one long-lived PostgreSQL connection for the whole session and
reopens it automatically if it drops; opening a fresh connection per query made
each statement pay a full TLS handshake to the Supabase pooler. Errors raised by
the server are never retried (only a dead connection is), so a failed statement
cannot be executed twice.

Passwords are stored as salted scrypt hashes (`core/security.py`). Accounts
created before that change held unsalted SHA-256 values; those are verified once
and re-hashed with scrypt on the next successful login, so nobody has to reset
their password.

## Security notes

- This is a desktop client holding a database connection string. Anyone who has
  the `.env` file has those credentials: do not distribute it, and never ship a
  privileged database password with the app.
- Do not use a Supabase service-role key in a desktop client. For public or
  multi-user distribution, place a trusted backend API between the client and
  Supabase and enforce authorization there.
- The one-time MySQL → Supabase import that was previously in `scripts/` has been
  removed because the data now lives in Supabase. It remains available in the
  git history if it is ever needed again.


## Data safety

- Delete actions on budgets, allocations, expenses and liquidations remove the record permanently. A delete that would leave dependent records behind is blocked until those are deleted first. Users are deactivated or reactivated from User Management; an inactive user can then be permanently deleted after admin password confirmation.
- Approval of a request is one database transaction.
- Audit history is append-only: a database trigger refuses any UPDATE or DELETE
  on `audit_logs`, so no account can rewrite it from the app. Nothing in the
  application deletes audit rows; the screen only reads them.
- A requester can never approve or reject their own budget request, and a
  rejection always carries a reason; both rules are database triggers as well as
  screen checks.

### Environment

The ZIP includes the original `.env` as requested. Keep it private; it contains database access credentials.


## Password reset by email (SMTP)

Forgot password now works in three steps: enter your email, enter the 6-digit
code that was emailed, then set a new password. Mail is sent with Python's
`smtplib` using the `SMTP_*` values in `.env` (Gmail: port 587 with an App
Password). Codes last 10 minutes, are single use, allow 5 wrong guesses, and can
be resent once a minute (5 requests per hour per address). Only a hash of each
code is stored, in the `password_reset_codes` table
(`docs/migrations/001_password_reset_codes.sql`). The reset only works for an
account whose email matches, so keep each user's email correct in Settings.

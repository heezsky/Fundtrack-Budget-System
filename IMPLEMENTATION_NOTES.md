# FundTrack implementation notes

This package was updated to align its workflow and financial calculations with the supplied FundTrack System Contents and Flow TXT.

## Accounting rules implemented

- Total expenses are derived from active expense records only.
- Liquidations are supporting records and are not added to expenses a second time.
- Remaining balance is allocated amount minus active recorded expenses, on every screen and report.
- Rejected liquidations do not reserve funds or count toward an expense's linked total.
- Pending unlinked legacy disbursement records still reserve funds during balance validation; new liquidation records must link to an expense.
- A liquidation amount cannot exceed the supporting expense, and linked liquidations for an expense cannot total more than that expense.

## Request approvals

- Requests start Pending and cannot be counted in allocations before approval.
- Approvals are performed in a database transaction and re-check Pending status under a row lock.
- An approval uses the matching active event budget plan first, then a General Fund plan. It checks available plan capacity before changing the allocation.
- If no active plan exists for the requested event/year, approval creates an event plan equal to the approved request amount. If a plan exists but lacks capacity, the confirmation shows the shortfall and approval raises the plan total by that amount (audited).
- Existing allocations for the same event and plan are increased rather than duplicated.

## Deleting records

- Budget, allocation, expense and liquidation delete actions remove the row permanently (no archiving).
- A delete is blocked while dependent records exist (for example a budget with allocations); delete those first.
- Deleting the last budget or allocation that uses an Event / Organization also removes that event so it no longer appears in dropdowns.
- User delete actions deactivate accounts; saved financial records remain.
- Login/logout and major financial actions are audit-logged, including deletions.

## Supabase update


## Interface

- One navy blue theme with light and dark appearance; no colour selector.
- Desktop window only; phone layouts are not a target.

## Verification performed

- Not tested against the live Supabase project or on Windows. Try the workflow there before using real financial data.

## Account, approval and password-reset changes

- **Edit Profile** now edits Username, Full Name, Email, School ID, Department and Course & Year Level. Required fields and duplicate username / email / School ID are checked; Role and active status are never part of the form or its UPDATE.
- **Admin budget requests are auto-approved.** The role is read from the `users` table at save time. The request is saved and approved at once with the normal approval transaction (plan and allocation updated, audited, remarks "Auto-approved"), so it never appears in the Approval Workflow queue. Requests from other roles stay Pending. Budget plans themselves have no status column; Budget Planning is Admin-only and takes effect immediately.
- **Forgot password** is email -> "Enter Your Code" -> new password (`core/password_reset.py`, `core/mailer.py`). Supabase Auth is not used by this project, so it uses the server-side OTP bridge described in the task: secure random code, hashed storage, 10-minute expiry, 5 attempts, 60 s resend cooldown, 5 requests/hour, single-use code and token. The new password must be 8+ characters with a letter and a number.
- Database change: one new table, `password_reset_codes` (see `docs/migrations/001_password_reset_codes.sql`). No other table or column was added.
- Limit to know about: FundTrack is a desktop app that connects to Postgres directly, so the reset logic runs on the user's machine with the database credentials from `.env`. For a hardened public deployment, move `core/password_reset.py` into a Supabase Edge Function so the credentials never reach the client.

## Login screen update (2026-12-04)

- **Card size:** 440 px wide, 40 px side padding, 50 px inputs and Log in button,
  84 px logo (`LOGIN_*` constants in `ui/views/authentication.py`). A width strut
  keeps the card at that width; on narrow windows the margin shrinks first, on short
  windows the card scrolls with the mouse wheel instead of shrinking controls.
- **Authentication:** unchanged. FundTrack signs in against the `users` table in the
  Supabase PostgreSQL database (username first, then email); it does not use Supabase
  Auth, so there is no Supabase session token to persist.
- **Remember me:** because no session token exists, it does NOT keep the user signed in.
  When ticked, the typed email/username is saved after a successful login. Nothing is
  saved when it is unticked. Passwords and tokens are never stored.
- **Saved suggestions:** `config/preferences.py` keeps up to 8 identifiers in
  `%LOCALAPPDATA%\FundTrack\saved_logins.json` (Windows) or `~/.config/fundtrack/`,
  outside the project folder. The Email or Username box shows them in a dropdown on
  focus/typing; the x beside an entry removes it. An older `.fundtrack_prefs.json` is
  migrated once and deleted.
- **Registration (Sections F/G):** already present (`restrict_input` with
  `letters_and_spaces`, `email_characters`, `without_spaces`, plus final validation in
  `register()`); left unchanged.
- **Testing:** `config/preferences.py` and the registration filters were unit-tested.
  The CustomTkinter window could NOT be launched in the build environment (no
  tkinter/customtkinter, no display), so the visual size, dropdown placement and
  scrolling must be checked by running `python main.py` on your machine.


## Login and registration notes (2026-12-04)

- **Authentication:** FundTrack signs in against its own `users` table (salted
  scrypt hashes) over the Supabase PostgreSQL connection in `.env`. Supabase
  Auth is not used, so there is no Supabase session or token. A username is
  looked up first, then an email; both are matched in the same table, and
  failures give one generic message.
- **Remember me:** because no session token exists, the checkbox cannot keep
  anyone signed in (storing a password or token locally would be unsafe).
  When ticked, only the email/username is saved after a successful sign-in, in
  `%LOCALAPPDATA%\FundTrack\saved_logins.json` (`~/.config/fundtrack` on
  Linux/macOS), and offered as a suggestion. Each suggestion has an x to remove
  it. Unticked: nothing new is saved.
- **Forgot password:** emailed verification code -> code entry -> new password
  (`core/password_reset.py`, SMTP settings in `.env`). Codes are stored hashed
  in `password_reset_codes`; unknown emails follow the same steps.
- **Terms/Privacy:** the footer link opens a themed window (`show_terms`).
  Replace its wording if the college supplies official text.
- **Card:** 440 px wide, 50 px fields, soft shadow rim; height is content
  driven (about 700 px) and scrolls on short windows.
- **Input rules:** Full Name and Department letters/spaces only; Email ASCII
  letters, digits and `@ . _ - +` only, validated with a strict format check
  (`core.security.is_valid_email_format`, also used by Forgot password);
  Username and Password block spaces. Filtering runs on typing and paste and
  again before the database insert.

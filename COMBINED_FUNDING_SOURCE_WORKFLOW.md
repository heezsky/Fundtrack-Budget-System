# Combined Funding Source and Funding Records Workflow

## Changes
- The Funding Sources `Add Source` action opens one combined form.
- The form asks for a funding source name and whether funds have already been received.
- If funds have not been received, only the source is inserted into `funding_sources`.
- If funds have been received, the form requires a positive amount and a selected receipt date, and inserts both the source and initial receipt.
- The source and initial receipt are inserted in one PostgreSQL transaction, so a receipt insert failure rolls back the source insert too.
- Date Received is selected through an in-app calendar picker. Future dates are disabled and rejected by validation.
- Reference Number and Remarks are optional.
- The Funding Records window is a read-only monitoring/history interface with Total Funds Received, record count, receipt history, Refresh, and Close.
- The separate Add Funding Record button, popup form, and its UI handler have been removed.
- Existing funding records remain in Supabase and continue to appear in Funding Records history.
- Existing funding source rename/deactivate behavior and the `funding_sources` / `funding_records` schema are preserved.

## Database migration
No new migration is required for this UI change. It uses the existing tables and columns from migrations `002_monitoring_security.sql` and `004_funding_records.sql`.

## Verification
Python syntax compilation is performed for all project Python files. Live Supabase reads/writes, RLS behavior, and full UI interaction testing require the project's configured Supabase connection and a running desktop environment; these are not claimed as completed unless tested in that environment.

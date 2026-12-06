# FundTrack review and validation — 2026-12-04

## Scope

Reviewed the existing Budget Planning and Dashboard implementation against
`SYSTEM_FLOW_AND_CONTENTS.txt`, `docs/FundTrack_System_Contents_and_Flow_Prompt_UPDATED.txt`,
`docs/IMPLEMENTATION_NOTES.md`, and `docs/MONITORING_CHANGES.md`.

## Change made

- `ui/views/budget_planning.py`: the Budget Plan details now show both
  **Remaining Budget** (`total budget - recorded expenses`) and
  **Remaining Allocated Balance** (`allocated funds - recorded expenses`).
  This makes the two distinct balances explicit and aligns the detail view
  with the project's documented accounting definitions.
- No database tables, columns, relationships, SQL migrations, connection
  settings, or existing module structures were changed.

## Checks performed

- `python -m compileall -q core ui database config main.py` — passed.
- `core.finance` focused checks — passed (8 assertions covering centavo
  rounding, non-finite input, utilization percentages, thresholds, and summary
  arithmetic).
- Manual source review of Budget Planning and Dashboard calculation/query
  paths — completed. Existing dashboard alerts include pending requests,
  low allocated balances, over-allocated plans, utilization thresholds,
  individual plan utilization, and liquidation deadlines.

## Not performed / limitations

- Full application launch and visual UI checks were not possible because
  `customtkinter` is not installed in this build environment.
- Database integration and live Supabase checks were not performed because
  `psycopg2` is not installed here and no live database session was available.
- `pyflakes` checks were not performed because `pyflakes` is not installed.
- End-to-end create/edit/delete, approval, expense, liquidation, and report
  workflows were not executed. Please test these in your configured Windows
  environment before using real financial data.

## Backup

The original uploaded ZIP is preserved separately as
`FundTrack_Original_Backup.zip` alongside the updated project archive.


## Follow-up UI and document-preview fixes

- `ui/views/dashboard.py`: grouped Budget Overview separators and legend rows in
  one shared-width container so all divider edges use exactly the same margins.
- `ui/views/users.py`: removed glyph icons from Edit / Activate / Deactivate /
  Delete; standardized their dimensions and light-blue styling; added a native
  green status dot beside Active while retaining red Inactive text.
- `ui/widgets/attachments_ui.py`: improved preview handling for stored and
  locally selected attachments. Images use the actual image bytes, PDFs use
  PyMuPDF with the external-viewer fallback when PyMuPDF is unavailable, and
  DOCX files show extracted document text in-app with an Open Original option.
  Temporary preview copies now use unique filenames to avoid collisions.
- The inspected project stores attachment bytes in PostgreSQL
  `attachments.content` (see `core/attachments.py`); it does not retrieve files
  from a Supabase Storage bucket. The existing database-backed implementation
  was retained rather than introducing an unconfigured Storage integration.
- `python -m compileall` passed after these edits.

## Follow-up validation limitations

- No live database or real user attachment records were available in this
  environment, so actual saved-file retrieval and UI preview behavior still
  require verification in the configured Windows application.
- `customtkinter` and `psycopg2` are not installed in this build environment;
  the desktop UI and database integration could not be launched here.

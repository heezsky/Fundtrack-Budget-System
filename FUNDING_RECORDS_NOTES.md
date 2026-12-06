# Funding Sources and Funding Records

Funding Sources stores the declared origin of funds (for example, CHED or School Fund).
Funding Records stores money actually received. Creating a source, budget plan, or approved
request does not create a receipt.

## Supabase setup

1. Run `docs/migrations/002_monitoring_security.sql` if it has not already been applied.
   This migration creates `funding_sources` and adds its optional link to budget plans.
2. Run `docs/migrations/004_funding_records.sql` in the Supabase SQL Editor.
3. Restart FundTrack and open Budget Planning > Funding Sources > Funding Records.

Migration 004 is additive and rerunnable. It does not drop tables or delete records.
The application uses a direct PostgreSQL connection from the configured Supabase database
URL; do not put a Supabase service-role key in the desktop application.

## Current behavior

- Admins can add, rename, and turn off funding sources.
- Inactive sources are excluded from new source selections; existing references remain.
- Admins can record actual receipts against active sources.
- Funding Records displays total received, record count, date, reference, remarks, and recorder.
- Planned budget amounts and approved requests are not counted as receipts.

## Remaining accounting scope

This feature records receipts and does not yet enforce source-level allocation limits or
calculate source-level expense balances. Those require reconciliation with existing
allocation, expense, approval, and liquidation rules. Do not treat the total received as
the remaining available balance.

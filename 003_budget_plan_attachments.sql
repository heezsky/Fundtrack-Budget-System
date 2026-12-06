-- FundTrack migration 003: supporting documents for budget plans.
--
-- Additive and rerunnable. Existing expense and liquidation attachments remain
-- attached to their original records. Run this migration in the Supabase SQL
-- editor before using the Budget Plan upload feature.

ALTER TABLE attachments
    ADD COLUMN IF NOT EXISTS budget_id BIGINT
    REFERENCES budgets(budget_id) ON DELETE CASCADE;

-- An attachment must belong to exactly one record type.
ALTER TABLE attachments
    DROP CONSTRAINT IF EXISTS attachments_one_parent;

ALTER TABLE attachments
    ADD CONSTRAINT attachments_one_parent
    CHECK (num_nonnulls(expense_id, liquidation_id, budget_id) = 1)
    NOT VALID;

-- Extend the existing safe allow-list for WebP images and DOCX documents.
ALTER TABLE attachments
    DROP CONSTRAINT IF EXISTS attachments_type;

ALTER TABLE attachments
    ADD CONSTRAINT attachments_type
    CHECK (
        mime_type IN (
            'application/pdf',
            'application/msword',
            'image/jpeg',
            'image/png',
            'image/webp',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
    ) NOT VALID;

CREATE INDEX IF NOT EXISTS attachments_budget_idx
    ON attachments (budget_id);

-- FundTrack migration 002: monitoring and security additions.
--
-- Additive and rerunnable: every statement is guarded, nothing is dropped and
-- no existing row is rewritten. Run it in the Supabase SQL editor (or with
-- psql) once; running it again changes nothing and never fails.

-- ---------------------------------------------------------------------------
-- 1. Funding sources for budget plans
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS funding_sources (
    funding_source_id BIGSERIAL PRIMARY KEY,
    name              VARCHAR(120) NOT NULL UNIQUE,
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE budgets
    ADD COLUMN IF NOT EXISTS funding_source_id BIGINT
    REFERENCES funding_sources(funding_source_id);

ALTER TABLE budgets
    ADD COLUMN IF NOT EXISTS funding_reference VARCHAR(120);

CREATE INDEX IF NOT EXISTS budgets_funding_source_idx
    ON budgets (funding_source_id);

-- ---------------------------------------------------------------------------
-- 2. Receipts and supporting documents
--
-- Files live in the database (bytea) because this desktop client connects to
-- Postgres directly with no Supabase Auth session. A Storage bucket would need
-- the service-role key inside the client, which is never acceptable. Row Level
-- Security stays enabled on this table, so the anon/authenticated API roles see
-- nothing; only the application's own database connection reads it.
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS attachments (
    attachment_id  BIGSERIAL PRIMARY KEY,
    expense_id     BIGINT REFERENCES expenses(expense_id) ON DELETE CASCADE,
    liquidation_id BIGINT REFERENCES liquidations(liquidation_id) ON DELETE CASCADE,
    file_name      VARCHAR(255) NOT NULL,
    mime_type      VARCHAR(80) NOT NULL,
    file_size      INTEGER NOT NULL,
    content        BYTEA NOT NULL,
    uploaded_by    BIGINT REFERENCES users(user_id),
    uploaded_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT attachments_one_parent
        CHECK ((expense_id IS NOT NULL) <> (liquidation_id IS NOT NULL))
);

ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_size;
ALTER TABLE attachments ADD CONSTRAINT attachments_size
    CHECK (file_size > 0 AND file_size <= 5242880) NOT VALID;

ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_type;
ALTER TABLE attachments ADD CONSTRAINT attachments_type
    CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png')) NOT VALID;

CREATE INDEX IF NOT EXISTS attachments_expense_idx ON attachments (expense_id);
CREATE INDEX IF NOT EXISTS attachments_liquidation_idx ON attachments (liquidation_id);

-- ---------------------------------------------------------------------------
-- 3. Liquidation monitoring
-- ---------------------------------------------------------------------------

ALTER TABLE liquidations ADD COLUMN IF NOT EXISTS due_date DATE;
ALTER TABLE liquidations ADD COLUMN IF NOT EXISTS rejection_reason TEXT;
ALTER TABLE liquidations ADD COLUMN IF NOT EXISTS budget_request_id BIGINT
    REFERENCES budget_requests(budget_request_id);
ALTER TABLE liquidations ADD COLUMN IF NOT EXISTS resubmission_of BIGINT
    REFERENCES liquidations(liquidation_id);
ALTER TABLE liquidations ADD COLUMN IF NOT EXISTS submission_count INTEGER NOT NULL DEFAULT 1;

CREATE INDEX IF NOT EXISTS liquidations_due_date_idx ON liquidations (due_date);
CREATE INDEX IF NOT EXISTS liquidations_request_idx ON liquidations (budget_request_id);

-- Append-only record of every review decision and resubmission.
CREATE TABLE IF NOT EXISTS liquidation_history (
    history_id     BIGSERIAL PRIMARY KEY,
    liquidation_id BIGINT NOT NULL REFERENCES liquidations(liquidation_id) ON DELETE CASCADE,
    action         VARCHAR(30) NOT NULL,
    old_status     VARCHAR(30),
    new_status     VARCHAR(30),
    remarks        TEXT,
    acted_by       BIGINT REFERENCES users(user_id),
    acted_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS liquidation_history_record_idx
    ON liquidation_history (liquidation_id, acted_at);

-- ---------------------------------------------------------------------------
-- 4. Failed-login throttling
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS login_attempts (
    attempt_id   BIGSERIAL PRIMARY KEY,
    username     VARCHAR(255),
    succeeded    BOOLEAN NOT NULL DEFAULT FALSE,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS login_attempts_lookup_idx
    ON login_attempts (lower(username), attempted_at DESC);

-- ---------------------------------------------------------------------------
-- 5. Integrity rules enforced by the database itself
-- ---------------------------------------------------------------------------

-- Money columns cannot hold negative values. NOT VALID keeps any legacy row
-- from blocking the migration while still enforcing the rule on new writes.
ALTER TABLE expenses DROP CONSTRAINT IF EXISTS expenses_amount_positive;
ALTER TABLE expenses ADD CONSTRAINT expenses_amount_positive
    CHECK (amount > 0) NOT VALID;

ALTER TABLE liquidations DROP CONSTRAINT IF EXISTS liquidations_amount_positive;
ALTER TABLE liquidations ADD CONSTRAINT liquidations_amount_positive
    CHECK (amount > 0) NOT VALID;

ALTER TABLE allocations DROP CONSTRAINT IF EXISTS allocations_amount_not_negative;
ALTER TABLE allocations ADD CONSTRAINT allocations_amount_not_negative
    CHECK (allocated_amount >= 0) NOT VALID;

ALTER TABLE budgets DROP CONSTRAINT IF EXISTS budgets_total_positive;
ALTER TABLE budgets ADD CONSTRAINT budgets_total_positive
    CHECK (total_budget > 0) NOT VALID;

-- Audit history is append-only, whatever code (or person) is connected.
-- Only audit_logs is guarded: it is the table every screen writes and reads.
-- (audit_trail is a legacy table nothing uses, and its user_id foreign key is
-- ON DELETE SET NULL, which would make a user deletion fail on this trigger.)
CREATE OR REPLACE FUNCTION fundtrack_block_audit_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Audit history is append-only and cannot be changed';
END;
$$;

DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs;
CREATE TRIGGER audit_logs_append_only
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION fundtrack_block_audit_change();

-- Removes the guard from the unused legacy table if an earlier run added it.
DROP TRIGGER IF EXISTS audit_trail_append_only ON audit_trail;

-- A request can never be decided by the person who submitted it, and a
-- rejection always carries a reason.
CREATE OR REPLACE FUNCTION fundtrack_check_request_decision()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.status IN ('Approved', 'Rejected')
       AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF NEW.requested_by IS NOT NULL
           AND NEW.reviewed_by IS NOT NULL
           AND NEW.requested_by = NEW.reviewed_by THEN
            RAISE EXCEPTION 'A requester cannot approve or reject their own request';
        END IF;
        IF NEW.status = 'Rejected'
           AND COALESCE(btrim(NEW.remarks), '') = '' THEN
            RAISE EXCEPTION 'A rejection requires a reason in remarks';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS budget_requests_decision_guard ON budget_requests;
CREATE TRIGGER budget_requests_decision_guard
    BEFORE UPDATE ON budget_requests
    FOR EACH ROW EXECUTE FUNCTION fundtrack_check_request_decision();

-- Reviewing a liquidation requires a named reviewer and, for a rejection, a
-- reason. Every status change is copied into the append-only history table.
CREATE OR REPLACE FUNCTION fundtrack_check_liquidation_review()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF NEW.status IN ('Released', 'Rejected')
           AND NEW.approved_by IS NULL THEN
            RAISE EXCEPTION 'A reviewed liquidation needs a reviewer';
        END IF;
        IF NEW.status = 'Rejected'
           AND COALESCE(btrim(NEW.rejection_reason), btrim(NEW.remarks), '') = '' THEN
            RAISE EXCEPTION 'Rejecting a liquidation requires a reason';
        END IF;
        INSERT INTO liquidation_history
            (liquidation_id, action, old_status, new_status, remarks, acted_by)
        VALUES
            (NEW.liquidation_id, 'Status changed', OLD.status, NEW.status,
             COALESCE(NEW.rejection_reason, NEW.remarks), NEW.approved_by);
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS liquidations_review_guard ON liquidations;
CREATE TRIGGER liquidations_review_guard
    BEFORE UPDATE ON liquidations
    FOR EACH ROW EXECUTE FUNCTION fundtrack_check_liquidation_review();

-- ---------------------------------------------------------------------------
-- 6. Row Level Security on the new tables
--
-- The desktop client connects with the project's own database role, which owns
-- these tables and is therefore not filtered by RLS. Supabase's anon and
-- authenticated API roles get no policy here, so a leaked anon key still reads
-- nothing from receipts or login attempts. Existing tables keep the state they
-- already had (RLS enabled, no permissive policies).
-- ---------------------------------------------------------------------------

ALTER TABLE funding_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE liquidation_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_attempts ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON funding_sources, attachments, liquidation_history, login_attempts FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON funding_sources, attachments, liquidation_history, login_attempts FROM authenticated;
    END IF;
END;
$$;

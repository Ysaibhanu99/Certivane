-- ═══════════════════════════════════════════════════════════════
-- Certivane — Database Initialisation (Layer 1)
-- PostgreSQL 16 + pgvector
-- ═══════════════════════════════════════════════════════════════

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- ─── Organisations ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS organisations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255) NOT NULL UNIQUE,
    slug            VARCHAR(100) NOT NULL UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    max_users       INT NOT NULL DEFAULT 50,
    max_okf_size_gb INT NOT NULL DEFAULT 2,
    max_agent_tasks INT NOT NULL DEFAULT 3,
    system_prompt   TEXT DEFAULT ''
);

-- ─── Users ─────────────────────────────────────────────────────
-- SEC-08: Passwords hashed with bcrypt, cost factor >= 12
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    username        VARCHAR(100) NOT NULL,
    email           VARCHAR(255) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,  -- bcrypt hash, never plaintext
    role            VARCHAR(20) NOT NULL CHECK (role IN ('org_admin', 'operator', 'auditor')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(org_id, username),
    UNIQUE(org_id, email)
);

-- ─── API Keys ──────────────────────────────────────────────────
-- SEC-10: Keys stored as SHA-256 hashes, not plaintext
CREATE TABLE IF NOT EXISTS api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_id          UUID NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    key_hash        VARCHAR(64) NOT NULL UNIQUE,  -- SHA-256 of the actual key
    name            VARCHAR(100) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE
);

-- ─── Login Attempts (Rate Limiting) ────────────────────────────
-- SEC-09: 5 attempts per 10 minutes per IP
CREATE TABLE IF NOT EXISTS login_attempts (
    id              SERIAL PRIMARY KEY,
    ip_address      INET NOT NULL,
    attempted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    success         BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_login_attempts_ip_time
    ON login_attempts(ip_address, attempted_at);

-- ─── Audit Log (Hash-Chained, Append-Only) ─────────────────────
-- AUDIT-01: Database-level trigger blocks UPDATE and DELETE
-- AUDIT-02: Full entry schema
CREATE TABLE IF NOT EXISTS audit_log (
    id              BIGSERIAL PRIMARY KEY,
    event_type      VARCHAR(50) NOT NULL,
    actor           VARCHAR(255) NOT NULL,
    org_id          UUID NOT NULL REFERENCES organisations(id),
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    payload         JSONB NOT NULL DEFAULT '{}',
    payload_hash    VARCHAR(64) NOT NULL,   -- SHA-256 of payload
    original_payload_hash VARCHAR(64) NULL, -- SHA-256 of original full payload (before truncation)
    previous_hash   VARCHAR(64) NOT NULL,   -- Hash of previous entry (or 64 zeros for first)
    entry_hash      VARCHAR(64) NOT NULL,   -- SHA-256(previous_hash || event_type || actor || timestamp || payload_hash)
    truncated       BOOLEAN NOT NULL DEFAULT FALSE  -- AUDIT-07: payloads > 10000 chars
);

CREATE INDEX IF NOT EXISTS idx_audit_org ON audit_log(org_id);
CREATE INDEX IF NOT EXISTS idx_audit_event ON audit_log(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(timestamp);

-- ─── Agent Tasks ───────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS agent_tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    submitted_by    UUID NOT NULL REFERENCES users(id),
    task_description TEXT NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'running', 'completed', 'failed', 'timed_out')),
    agent_plan      JSONB,          -- Structured plan: {steps: [{step_number, action, justification, expected_output}]}
    agent_output    TEXT,
    context_used    JSONB,          -- Retrieved chunks with source tags
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ,
    error_message   TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_org ON agent_tasks(org_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON agent_tasks(status);

-- ─── Verification Results ──────────────────────────────────────
CREATE TABLE IF NOT EXISTS verification_results (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
    org_id          UUID NOT NULL REFERENCES organisations(id),
    overall_result  VARCHAR(10) NOT NULL CHECK (overall_result IN ('PASS', 'FAIL')),
    rule_results    JSONB NOT NULL DEFAULT '[]',  -- [{rule_id, result, reason}]
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─── Human Reviews ─────────────────────────────────────────────
-- PIPE-20: No output delivered without a review decision
-- PIPE-24: Reviewer cannot review their own submitted tasks
CREATE TABLE IF NOT EXISTS reviews (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE UNIQUE,
    org_id          UUID NOT NULL REFERENCES organisations(id),
    reviewer_id     UUID NOT NULL REFERENCES users(id),
    decision        VARCHAR(10) NOT NULL CHECK (decision IN ('approved', 'rejected')),
    rejection_reason TEXT,  -- Required when decision = 'rejected'
    override_reason  TEXT,  -- When reviewer overrides a FAIL verification
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─── OKF File Registry ────────────────────────────────────────
-- Tracks all OKF markdown files for fast lookup
CREATE TABLE IF NOT EXISTS okf_files (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    file_path       TEXT NOT NULL,          -- Relative path within org's okf dir
    type            VARCHAR(50) NOT NULL,   -- concept, metric, procedure, policy, reference
    title           VARCHAR(500) NOT NULL,
    source_file     VARCHAR(500) NOT NULL,  -- Original upload filename
    tags            TEXT[] DEFAULT '{}',
    trust_level     VARCHAR(10) NOT NULL DEFAULT 'medium' CHECK (trust_level IN ('low', 'medium', 'high')),
    verified        BOOLEAN NOT NULL DEFAULT FALSE,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(org_id, file_path)
);

CREATE INDEX IF NOT EXISTS idx_okf_org ON okf_files(org_id);
CREATE INDEX IF NOT EXISTS idx_okf_title ON okf_files USING gin(to_tsvector('english', title));
CREATE INDEX IF NOT EXISTS idx_okf_tags ON okf_files USING gin(tags);
CREATE INDEX IF NOT EXISTS idx_okf_verified ON okf_files(org_id, verified);

-- ─── Uploaded Files ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS uploaded_files (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
    uploaded_by     UUID NOT NULL REFERENCES users(id),
    original_name   VARCHAR(500) NOT NULL,
    mime_type       VARCHAR(100) NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    chunk_count     INT DEFAULT 0,
    ingest_status   VARCHAR(20) NOT NULL DEFAULT 'processing'
                    CHECK (ingest_status IN ('processing', 'completed', 'failed')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    error_message   TEXT
);

-- NOTE: Per-org embedding tables are created dynamically when an org is provisioned.
-- Schema: org_{org_id} with table "embeddings" containing a vector(768) column.
-- See app/services/org_provisioning.py for the dynamic schema creation.

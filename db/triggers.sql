-- ═══════════════════════════════════════════════════════════════
-- Certivane — Audit Log Tamper Protection Triggers
-- AUDIT-01 / SEC-15: Append-only at the database level
-- ═══════════════════════════════════════════════════════════════

-- Block UPDATE on audit_log
CREATE OR REPLACE FUNCTION fn_block_audit_update()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Certivane: UPDATE on audit_log is forbidden. The audit log is append-only.';
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- Block DELETE on audit_log
CREATE OR REPLACE FUNCTION fn_block_audit_delete()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Certivane: DELETE on audit_log is forbidden. The audit log is append-only.';
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- Attach triggers
DROP TRIGGER IF EXISTS trg_block_audit_update ON audit_log;
CREATE TRIGGER trg_block_audit_update
    BEFORE UPDATE ON audit_log
    FOR EACH ROW
    EXECUTE FUNCTION fn_block_audit_update();

DROP TRIGGER IF EXISTS trg_block_audit_delete ON audit_log;
CREATE TRIGGER trg_block_audit_delete
    BEFORE DELETE ON audit_log
    FOR EACH ROW
    EXECUTE FUNCTION fn_block_audit_delete();

-- ═══════════════════════════════════════════════════════════════
-- Helper: Create per-org embedding schema
-- Called by the application when a new org is provisioned.
-- ═══════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION fn_create_org_schema(p_org_id TEXT)
RETURNS VOID AS $$
DECLARE
    schema_name TEXT := 'org_' || replace(p_org_id, '-', '_');
BEGIN
    -- Create isolated schema (ORG-02)
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', schema_name);

    -- Create embeddings table with pgvector
    EXECUTE format('
        CREATE TABLE IF NOT EXISTS %I.embeddings (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            okf_file_id UUID NOT NULL,
            chunk_index INT NOT NULL,
            content     TEXT NOT NULL,
            embedding   vector(768),
            metadata    JSONB DEFAULT ''{}'',
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )', schema_name);

    -- Create HNSW index for fast similarity search
    EXECUTE format('
        CREATE INDEX IF NOT EXISTS idx_%s_embedding
        ON %I.embeddings USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    ', replace(p_org_id, '-', '_'), schema_name);
END;
$$ LANGUAGE plpgsql;

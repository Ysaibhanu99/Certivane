# Certivane — Rules Specification

**Version:** 1.0  
**Applies To:** All components, operators, agents, and organisations running on a Certivane instance  
**Authority:** These rules are enforced by the system, not by convention. Violations either block execution or raise a verification failure that must be resolved by a human.

---

## 1. Organisation Rules

### 1.1 Definition
An **Organisation (Org)** is a logical tenant inside a Certivane instance. Each org has its own isolated knowledge base, agent workspace, user list, and audit log namespace.

### 1.2 Org Isolation Rules

| Rule | Description |
|------|-------------|
| ORG-01 | An org's OKF bundle directory SHALL be stored at `/data/orgs/{org_id}/okf/`. No org SHALL read another org's directory. |
| ORG-02 | An org's pgvector data SHALL be stored in a PostgreSQL schema named `org_{org_id}`. Cross-schema queries from the application layer are forbidden. |
| ORG-03 | An org's audit log entries SHALL carry an `org_id` field. The audit API SHALL filter by `org_id` before returning results. |
| ORG-04 | A user authenticated under Org A SHALL receive a 403 for any endpoint that serves Org B's data, even if they guess the URL. |
| ORG-05 | Org provisioning (creation, deletion) is an admin-only operation. No operator or reviewer role can create or delete an org. |

### 1.3 Org Roles

| Role | Permissions |
|------|-------------|
| `org_admin` | Upload knowledge, configure verification rules, manage org users, read audit log |
| `operator` | Submit tasks, view agent outputs, approve/reject in human review |
| `auditor` | Read-only access to audit log and verification results. Cannot submit tasks. |

### 1.4 Org Limits (Default, Configurable)

| Limit | Default |
|-------|---------|
| Max OKF bundle size | 2 GB per org |
| Max concurrent agent tasks | 3 per org |
| Max users per org | 50 |

---

## 2. Security Rules

### 2.1 Network Security

| Rule | Description |
|------|-------------|
| SEC-01 | All Docker containers SHALL run on an internal-only Docker network (`--internal` flag). No container SHALL have a route to the public internet. |
| SEC-02 | The Ollama container SHALL NOT have port 11434 exposed to the host machine in production. Access is internal-network-only via the FastAPI backend. |
| SEC-03 | The PostgreSQL container SHALL NOT have port 5432 exposed externally. Database is accessible only from within the internal Docker network. |
| SEC-04 | The FastAPI backend is the only container with a port exposed to the host machine (default: 8000). All client access flows through this single entrypoint. |
| SEC-05 | TLS SHALL be enforced on the FastAPI port in production deployments. Self-signed certificates are acceptable for on-premise use. |

### 2.2 Authentication & Access

| Rule | Description |
|------|-------------|
| SEC-06 | All API endpoints (except `/health`) SHALL require a valid JWT token. |
| SEC-07 | JWT tokens SHALL expire after 8 hours. No indefinite sessions. |
| SEC-08 | Passwords SHALL be hashed using bcrypt with a minimum cost factor of 12. Plaintext passwords SHALL never be stored or logged. |
| SEC-09 | Failed login attempts SHALL be rate-limited: 5 attempts per 10 minutes per IP. |
| SEC-10 | API keys (for programmatic access) SHALL be stored as SHA-256 hashes, not plaintext. |

### 2.3 Data Security

| Rule | Description |
|------|-------------|
| SEC-11 | Uploaded files SHALL be scanned for MIME type before processing. Accepted types: `application/pdf`, `text/plain`, `text/markdown`. All others are rejected. |
| SEC-12 | Uploaded files SHALL be stored in the org's directory only. Path traversal inputs SHALL be sanitised and rejected. |
| SEC-13 | OKF bundle files SHALL NOT be served directly to the browser. They are internal system files accessed only by the backend. |
| SEC-14 | Agent prompts and outputs SHALL not be cached in any external service, browser storage, or cloud logging endpoint. |
| SEC-15 | The audit log table SHALL be append-only at the database level using a PostgreSQL trigger that blocks `UPDATE` and `DELETE` on the audit table. |

---

## 3. Pipeline Rules

### 3.1 Upload & Ingest

| Rule | Description |
|------|-------------|
| PIPE-01 | A file upload SHALL immediately trigger ingestion. Files are not stored in a raw "pending" state visible to agents. |
| PIPE-02 | The ingestor SHALL chunk documents into units of no more than 512 tokens each (configurable). A chunk SHALL not split mid-sentence. |
| PIPE-03 | Every chunk SHALL produce one OKF Markdown file AND one pgvector embedding. Both must succeed for the ingest to be marked complete. If either fails, the ingest is marked failed and the operator is notified. |
| PIPE-04 | Ingest events SHALL be written to the audit log with: `event_type: INGEST`, `source_file`, `chunk_count`, `org_id`, `actor` (the uploading user). |

### 3.2 Retrieval Router (Parallel Fusion)

| Rule | Description |
|------|-------------|
| PIPE-05 | The retrieval router SHALL query OKF and pgvector in parallel for every retrieval request. Neither source is a fallback — both always run. |
| PIPE-06 | OKF lookup uses keyword matching on frontmatter fields (`title`, `tags`) and link traversal. pgvector uses embedding similarity search. |
| PIPE-07 | Results from both sources SHALL be passed to a fusion re-ranker. OKF results with `verified: true` receive a score boost of +0.3 (configurable). Results with `trust_level: high` receive an additional +0.1 boost. |
| PIPE-08 | The fusion re-ranker SHALL deduplicate chunks present in both OKF and pgvector results, tag each result with its source (`okf`, `rag`, or `both`), and return the top-k results (default k=5). |
| PIPE-09 | Every retrieval query SHALL be logged: query text, sources queried (always both), OKF result count, RAG result count, final fused result count, and chunks returned with source tags. |

### 3.3 Agent Execution (Plan & Act)

| Rule | Description |
|------|-------------|
| PIPE-10 | The agent SHALL receive: the operator's task, retrieved context, and org-level system prompt. It SHALL receive nothing else. |
| PIPE-11 | The agent SHALL produce a structured plan in the following format before any action: `{steps: [{step_number, action, justification, expected_output}]}`. |
| PIPE-12 | The agent SHALL NOT make any HTTP calls. All reasoning is local. Ollama is the only external call the agent makes, and Ollama is internal-network only. |
| PIPE-13 | Agent execution SHALL have a timeout: default 120 seconds. Timed-out tasks are marked failed and logged. |
| PIPE-14 | For vision tasks, Moondream is called with the image. Moondream output is treated as retrieved context, not a final answer. It is passed to the main agent for reasoning. |

### 3.4 Verification

| Rule | Description |
|------|-------------|
| PIPE-15 | Verification runs on every agent output before human review. It cannot be skipped. |
| PIPE-16 | The verification engine runs all registered rules in sequence. A single failing rule marks the output as FAILED. |
| PIPE-17 | Verification rules are pluggable: a rule is a Python class implementing the `BaseRule` interface (`def check(output, context) -> VerificationResult`). Rules are registered in `config/rules.yaml`. |
| PIPE-18 | A FAILED output is shown to the human reviewer with the failing rule name and reason. The reviewer may override the failure with a documented reason. All overrides are logged. |
| PIPE-19 | Verification events SHALL be logged: `event_type: VERIFY`, `rule_id`, `result` (PASS/FAIL), `reason`, `agent_task_id`. |

### 3.5 Human Review

| Rule | Description |
|------|-------------|
| PIPE-20 | No agent output SHALL be delivered to an operator without a review decision on record. This is a hard system constraint, not a UI convention. |
| PIPE-21 | The reviewer sees: task description, retrieved context with source labels, agent plan, agent output, and verification result. |
| PIPE-22 | Approve: the output proceeds to delivery and is logged. |
| PIPE-23 | Reject: the reviewer must provide a reason. The task is marked rejected, the reason is logged, and the operator is notified. |
| PIPE-24 | A reviewer cannot review their own submitted tasks. |
| PIPE-25 | Review decisions are logged as audit events and cannot be modified after submission. |

### 3.6 Delivery

| Rule | Description |
|------|-------------|
| PIPE-26 | Delivery means the approved output is made visible to the operator in the UI. No external delivery (email, webhook, API push) without explicit operator configuration. |
| PIPE-27 | Delivered outputs are read-only. Operators cannot edit delivered content. |
| PIPE-28 | Delivery event is logged: `event_type: DELIVER`, `task_id`, `reviewer`, `org_id`, `timestamp`. |

---

## 4. OKF Rules

### 4.1 Bundle Structure

| Rule | Description |
|------|-------------|
| OKF-01 | An OKF bundle is a directory at `/data/orgs/{org_id}/okf/`. It contains only `.md` files. |
| OKF-02 | No subdirectories deeper than two levels. Structure: `okf/{category}/{concept}.md`. |
| OKF-03 | OKF files are written by the ingestor only. Operators and agents cannot write directly to the bundle. |

### 4.2 Frontmatter Requirements

Every OKF file must begin with a YAML frontmatter block:

```yaml
---
type: [concept | metric | procedure | policy | reference]   # REQUIRED
title: "Short descriptive title"                            # REQUIRED
source_file: "original_upload_filename.pdf"                 # REQUIRED
ingested_at: "2026-10-15T10:00:00Z"                        # REQUIRED
verified: false                                             # REQUIRED; set to true by reviewer
tags: [tag1, tag2]                                         # OPTIONAL
trust_level: [low | medium | high]                         # OPTIONAL; default: medium
---
```

| Rule | Description |
|------|-------------|
| OKF-04 | A file missing the `type` field SHALL be rejected by the ingestor and not written to the bundle. |
| OKF-05 | `verified: false` is the default for all machine-ingested files. A file must be manually reviewed and marked `verified: true` by an org_admin before it is used in the verification step. |
| OKF-06 | `trust_level: high` may only be set by an org_admin, not the ingestor. |
| OKF-07 | Cross-links between OKF files use standard Markdown links `[concept](../category/concept.md)`. Broken links are flagged at retrieval time and logged. |

### 4.3 OKF in Verification

| Rule | Description |
|------|-------------|
| OKF-08 | The verification engine checks agent outputs against OKF files with `verified: true` only. Unverified files are never used as a verification reference. |
| OKF-09 | If an agent output references a claim not found in any `verified: true` OKF file, it is flagged as UNGROUNDED and requires human override. |

---

## 5. Audit Log Rules

| Rule | Description |
|------|-------------|
| AUDIT-01 | The audit log is a PostgreSQL table with a database-level trigger blocking UPDATE and DELETE. |
| AUDIT-02 | Entry schema: `id` (serial), `event_type`, `actor`, `org_id`, `timestamp`, `payload` (JSONB), `payload_hash` (SHA-256 of payload), `previous_hash`, `entry_hash`. |
| AUDIT-03 | `entry_hash = SHA256(previous_hash \|\| event_type \|\| actor \|\| timestamp \|\| payload_hash)`. The `\|\|` operator is string concatenation. |
| AUDIT-04 | The first entry in a new org's log uses `previous_hash = "0000...0000"` (64 zeros). |
| AUDIT-05 | A `/audit/verify` endpoint recalculates every entry's hash from scratch and reports any mismatch. This endpoint is available to `auditor` and `org_admin` roles only. |
| AUDIT-06 | The audit log is queryable by `org_id`, `event_type`, `actor`, and `timestamp` range. Full-text search on `payload` is not exposed publicly. |
| AUDIT-07 | Audit log entries SHALL NOT include raw file contents or model outputs exceeding 10,000 characters. Long payloads are truncated and flagged as `truncated: true`. |

---

## 6. Agent Behaviour Rules

| Rule | Description |
|------|-------------|
| AGENT-01 | Agents are stateless between tasks. No conversation history is persisted. Each task starts fresh with the retrieved context. |
| AGENT-02 | Agents cannot access the OKF bundle directly. They receive context via the retrieval router only. |
| AGENT-03 | Agents cannot write to the OKF bundle, pgvector, or the audit log directly. All writes go through the backend API. |
| AGENT-04 | The agent system prompt is org-level and set by the org_admin. Operators cannot modify the system prompt. |
| AGENT-05 | Agents may not call any tool or plugin not explicitly registered in `config/tools.yaml` for the org. |

---

## 7. Rule Versioning

| Rule | Description |
|------|-------------|
| VER-01 | This rules document is versioned alongside the codebase. The version in this document must match `RULES_VERSION` in `config/settings.py`. |
| VER-02 | Any change to a rule requires an audit log entry of type `RULES_UPDATED`, recording the old version, new version, and the actor who deployed the change. |
| VER-03 | Deprecated rules must remain in this document marked `[DEPRECATED]` for one major version before removal. |

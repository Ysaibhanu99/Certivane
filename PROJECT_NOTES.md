# Certivane Project Notes

**Purpose:** A practical map of this repository: what Certivane is intended to do, what the current code implements, where the important files are, and how the components fit together. These notes reflect the checked-in source, not just the PRD. Keep this file current when behavior or architecture changes.

**Project identity:** Certivane — sovereign, on-premise agentic AI workbench. The PRD identifies team OG1, MRPL (Mangalore Refinery and Petrochemicals Limited), SIH problem statement SIH26117, Smart Automation / Software track. Product/rule version is `1.0`.

## 1. What the project does

Certivane is designed for an organisation to upload internal reference documents, turn them into a local structured knowledge bundle, and ask a local language model to reason over retrieved evidence. Each task gets a structured plan and answer, deterministic checks run against the answer, a human reviewer approves or rejects it, and system events are recorded in an append-only hash chain.

The core trust model is: **AI proposes; deterministic checks and a human review stand between the proposal and delivery.** Tenant data is separated by organisation. In Docker, FastAPI is the only published application port; PostgreSQL and Ollama are on an internal Docker network.

## 2. Main user roles

| Role | Current capabilities |
|---|---|
| `org_admin` | Upload knowledge, mark OKF chunks verified / set trust, manage users in their org, create an organisation (the route itself requires an org admin), submit tasks, review tasks, read audit data, export reports. |
| `operator` | Submit tasks, see tasks for their organisation, review another user's task, export reports. |
| `auditor` | Read/query and verify their organisation's audit chain, view tasks and export reports. The current audit API limits audit access to auditors and org admins. |

The database constrains role values to `org_admin`, `operator`, and `auditor`. Task submitters cannot review their own tasks.

## 3. End-to-end workflow in the current code

1. **Bootstrap** creates the initial MRPL organisation and demo accounts (`scripts/bootstrap.py`).
2. **Sign in** at `/auth/login`: organisation slug + username/password, bcrypt verification, failed-login IP throttling, and an eight-hour JWT. Successful sign-in is audited.
3. **Upload** via `POST /ingest/upload` (org admin): accept PDF, UTF-8 text, or Markdown; enforce the configured byte limit, MIME/content checks, filename sanitization, and a PDF page/time bound.
4. **Ingest** extracts text, chunks on sentence boundaries (approximately 1,800 characters), writes Markdown files with YAML frontmatter, registers chunks in PostgreSQL, requests 768-dimensional embeddings from Ollama, stores vectors in that org's pgvector schema, and records the ingest. A failed embedding prevents a completed ingest.
5. **Submit task** via `POST /tasks` or `POST /tasks/with-image`. The request runs synchronously through the API handler: task record and audit event, parallel retrieval, optional Moondream vision analysis, then a local Ollama plan-and-answer call.
6. **Retrieve evidence** by keyword/title/tag matching over OKF records and pgvector cosine similarity. The two searches are gathered concurrently, merged by OKF file ID, boosted for verified/high-trust material, tagged `okf` / `rag` / `both`, and cut to top-k (default 5). Retrieval is audited.
7. **Verify** completed answers using configured rules: grounding against verified retrieved chunks, trust level, and cited-source validity. Results are stored and a `VERIFY` audit event is appended. A rule failure is visible to the reviewer; approval then requires an override reason.
8. **Review** another user's completed task through `/reviews/pending`, then `POST /reviews/{task_id}` with approved/rejected. Rejection requires a reason. Approval appends `REVIEW` and `DELIVER` audit events.
9. **Export** a task as PDF, DOCX, Markdown, JSON, or CSV. Exports can include provenance (task/org/time/model/sources/verification/review and audit hash). Export action itself is audited.
10. **Audit** users query organisation-scoped events and run `/audit/verify`, which recalculates the payload and entry hashes and checks the link from the genesis hash onward.

## 4. Architecture and important files

### API and backend

- `app/main.py` — FastAPI setup, lifecycle/security headers/CORS/rate limiter, health endpoint, router registration, static frontend mount, global exception response.
- `app/database.py` — async SQLAlchemy engine, session dependency and transaction commit/rollback.
- `app/middleware/auth.py` — JWT-backed user loading, role checks, org access check and failed-login rate check.
- `app/rate_limit.py` — shared SlowAPI limiter.
- `app/routers/` — HTTP boundary, request validation and route-level access control:
  - `auth.py`: login and current-user profile.
  - `orgs.py`: org creation/listing and user management.
  - `ingest.py`: upload, uploaded-file and OKF listing, admin verification/trust setting.
  - `tasks.py`: task submission/list/detail, verification/review lookup, file exports.
  - `review.py`: pending queue, decisions and review history.
  - `audit.py`: filtered entries, chain verification and statistics.
- `app/services/` — domain behavior:
  - `auth.py`: bcrypt, JWT, API-key hashing helper.
  - `org.py`: org schema and filesystem provisioning.
  - `ingest.py`: content validation, parsing, chunking, OKF file creation, embeddings.
  - `retrieval.py`: parallel OKF + pgvector retrieval and fusion scoring.
  - `agent.py`: local Ollama / Moondream calls, response schema, task lifecycle.
  - `review.py`: review rules and delivery audit entry.
  - `audit.py`: payload hashing, chain append/verification, truncation evidence handling.
  - `output_generator.py`: shared task bundle, provenance and five export formats.
  - `circuit_breaker.py`: per-process failure/recovery state for local model services.
- `app/verification/` — pluggable async rule interface, config-driven loader and rules.
- `app/models/`, `app/schemas/` — SQLAlchemy persistence mappings and Pydantic API contracts.

### UI

- `frontend/index.html`, `frontend/dashboard.html` — login/redirect and dashboard markup.
- `frontend/js/api.js` — fetch wrapper; adds bearer token, handles 401 redirects, calls API.
- `frontend/js/boot.js` — development auto-login helper.
- `frontend/js/app.js` — UI rendering/interactions for tasks, knowledge, review queue, audit, settings, export modal and toast messages.
- `frontend/css/style.css` — responsive visual styling.

### Persistence, configuration and operations

- `db/init.sql` — PostgreSQL tables, indexes, pgvector extension, organisation/user/task/review/OKF/upload/audit schemas.
- `db/triggers.sql` — DB-level audit update/delete blockers and per-org embedding-schema helper.
- `config/settings.py` — environment-backed model, DB, security, file-size, timeout, retrieval and tenant settings.
- `config/rules.yaml` — enabled verification rule registry.
- `config/tools.yaml` — declared knowledge-search and image-analysis tools; current agent path does not use a general tool-dispatch loop.
- `docker-compose.yml`, `Dockerfile`, `requirements.txt` — three services (backend, PostgreSQL + pgvector, Ollama), persistent named volumes, internal-only Docker bridge, backend port 8000.
- `scripts/bootstrap.py` — first-org/demo-user bootstrap.
- `scripts/self_check.py` — assert-based checks for core algorithms/security utilities.
- `scripts/verify_audit_export.py` — offline verification for exported audit ledger data.
- `prd.md` — product requirements and target behavior.
- `rules.md` — detailed org, security, pipeline, OKF, audit and agent rules.
- `SECURITY_HARDENING_PROMPT.md` — historical hardening checklist/prompt; it is not runtime configuration.
- `data/orgs/...` — sample/generated local OKF chunk files.
- `backend.log`, `backend.err.log` — local run logs, not source-of-truth documentation.

Generated `__pycache__` files are interpreter artifacts and not part of the functional architecture.

## 5. Data model

| Table | Purpose |
|---|---|
| `organisations` | Tenant identity, active state, quota defaults and per-org system prompt. |
| `users` | Org-scoped identity, bcrypt password hash, role and active state. |
| `api_keys` | API-key hash schema exists; API-key issuance/authentication routes are not currently implemented. |
| `login_attempts` | Per-IP login success/failure records used for failed-attempt checks. |
| `agent_tasks` | Submitted task, status, plan JSON, output, retrieval context and completion/error state. |
| `verification_results` | One task's overall PASS/FAIL and rule results. |
| `reviews` | One immutable decision per task, reviewer, reason/override reason. |
| `okf_files` | Org-scoped searchable index and trust/verification metadata for each OKF chunk. |
| `uploaded_files` | Upload metadata and ingestion state/count. Raw uploads are processed in memory rather than kept as uploaded originals. |
| `audit_log` | Org-scoped event payload hashes and SHA-256 chain fields; DB triggers reject UPDATE/DELETE. |
| `org_<uuid>.embeddings` | Dynamically provisioned tenant schema; each row stores chunk text, 768-d vector and metadata, indexed with HNSW. |

OKF files are stored under `/data/orgs/{org_id}/okf/{category}/...` in deployment (configurable through `OKF_BASE_PATH`). Frontmatter currently includes `type`, `title`, `source_file`, `ingested_at`, `verified`, `tags`, and `trust_level`. New chunks default to medium trust and unverified; org admins can update verification/trust metadata in PostgreSQL.

## 6. Audit integrity details

- Payloads are normalized to JSON-safe values and serialized with sorted keys before SHA-256.
- Payloads longer than 10,000 serialized characters are replaced with a bounded preview; the original full-payload hash and length are retained to bind the truncated evidence.
- Entry hash formula: `SHA256(previous_hash + event_type + actor + timestamp_iso + payload_hash)`.
- First entry uses 64 zeroes as the genesis previous hash.
- An org-scoped PostgreSQL transaction advisory lock serializes append operations so concurrent writers do not branch a tenant chain. It is held through the surrounding transaction commit.
- The DB trigger protects against normal UPDATE/DELETE operations on `audit_log`; chain verification detects payload, hash and previous-link mismatches.
- `scripts/verify_audit_export.py` supports offline verification of exported JSON ledger records.

## 7. API route map

| Method and path | Purpose / access |
|---|---|
| `GET /health` | Unauthenticated health/version response. |
| `POST /auth/login`, `GET /auth/me` | Login; authenticated user profile. |
| `POST /orgs`, `GET /orgs` | Create org (requires org admin); list current user's org. |
| `POST /orgs/{org_id}/users`, `GET /orgs/{org_id}/users` | Org-admin user management, restricted to caller's org. |
| `POST /ingest/upload` | Admin-only PDF/TXT/MD upload and ingest; 5/minute. |
| `GET /ingest/files`, `/ingest/uploads`, `/ingest/okf` | List tenant uploads and indexed OKF records. |
| `POST /ingest/okf/{file_id}/verify` | Admin-only verified/trust metadata update. |
| `POST /tasks` | Operator/admin task submission; 10/minute. Runs to completion synchronously. |
| `POST /tasks/with-image` | Task with image for Moondream analysis. |
| `GET /tasks`, `GET /tasks/{task_id}` | Tenant-scoped task list/detail. |
| `GET /tasks/{task_id}/verification`, `/review` | Read task verification/review state. |
| `GET /tasks/{task_id}/export` | Task export in one of five formats; operator/admin/auditor; 20/minute. |
| `GET /reviews/pending`, `POST /reviews/{task_id}`, `GET /reviews/history` | Review queue, immutable decision, review history. |
| `GET /audit`, `/audit/entries`, `/audit/verify`, `/audit/stats` | Org-admin/auditor audit query, chain check and statistics. |
| `/docs`, `/redoc` | FastAPI interactive API documentation. |

## 8. Running and configuration notes

### Docker path

Compose expects a `.env` containing at least `POSTGRES_PASSWORD` and `JWT_SECRET_KEY`; it deliberately fails if either is omitted. It publishes backend port 8000 and keeps PostgreSQL/Ollama unexposed on an `internal: true` network. Named volumes preserve database data, OKF bundles and Ollama models.

The Docker image installs Python dependencies and copies backend/config/db source. Compose mounts `frontend/` read-only into `/app/frontend`. Database init SQL runs when the PostgreSQL data volume is first initialized. The bootstrap script is a separate first-run action; the compose file does not invoke it automatically.

### Main environment settings

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`; `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRY_HOURS`; `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL`, `OLLAMA_VISION_MODEL`; `MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES`, `PDF_PARSE_TIMEOUT_SECONDS`, `AGENT_TIMEOUT_SECONDS`; `RETRIEVAL_TOP_K`, `OKF_VERIFIED_BOOST`, `OKF_HIGH_TRUST_BOOST`; `ENVIRONMENT`, `CORS_ORIGINS_RAW`, `OKF_BASE_PATH`; and org quota defaults. See `config/settings.py` for authoritative defaults and validation.

Ollama defaults are `llama3.2`, `nomic-embed-text`, and `moondream`. Model images/downloads must be available in the Ollama volume for inference. No model pull/init script is present in this repository.

The bootstrap script currently creates `admin`, `operator1`, and `auditor1` with demo passwords printed in the source. Treat these only as local/demo credentials and change/remove them before any real deployment.

## 9. Current implementation versus PRD target

The following points matter when planning or describing the project:

- **No streaming chat yet:** task generation waits for retrieval and Ollama inside the POST request; UI receives a completed task response. No SSE/WebSocket streaming route exists.
- **Task quota/concurrency values are metadata only:** `max_agent_tasks` is provisioned but no per-org queue/semaphore enforcement is apparent. Task calls run in request handlers.
- **Org provisioning access model:** `POST /orgs` is restricted to an existing `org_admin`, rather than a separate system/root administrator. There is no delete-org API.
- **Org admin bootstrap requirement:** API org creation requires an already authenticated org-admin, so initial creation is performed by bootstrap script.
- **Verification is heuristic:** grounding uses word overlap with verified retrieved content; trust checks whether all retrieved chunks are low trust; citations check a limited filename pattern. These are deterministic guards, not semantic fact proving.
- **OKF verification metadata:** admin endpoint updates DB metadata; current code does not rewrite the YAML frontmatter file after verification/trust changes. Retrieval reads metadata from DB and file content from disk.
- **Retrieval scope:** OKF lookup is title/tags plus a simple content keyword score; no Markdown link traversal. The database query is limited before final scoring. RAG is best-effort and errors are swallowed into no RAG results.
- **Deduplication granularity:** fusion keys on OKF file ID (so it merges retrieval paths for a chunk), and the `both` source adds a small fusion bonus.
- **Vision input:** image is base64-encoded and passed to Moondream, but the upload route has no explicit image MIME/size validation comparable to document upload.
- **Review delivery semantics:** approval writes `DELIVER` audit event; output is available through task detail endpoints that are also generally available before review. The code does not implement a separate delivery-only read barrier, despite the intended hard gate. Review queue also includes completed tasks even if verification row is missing, labeling them `NOT_VERIFIED`.
- **Automatic export after approval:** no approval hook generates an export automatically. Exports are on-demand through the task export endpoint.
- **Export provenance hash:** current exporter reads the latest audit-chain hash for the organisation, not a task-specific audit entry hash. Thus it points to the chain tail at export time.
- **Export section switches:** endpoint exposes plan/context/verification toggles. Executive summary, full output and provenance defaults remain enabled; CSV uses its own fixed tabular layout.
- **Frontend role experience:** dashboard has task, knowledge, review, audit and settings views with role-aware actions in JavaScript, but there is no demonstrated backend-provided dynamic dashboard configuration or full org-management screen.
- **Development auto-login:** `frontend/js/boot.js` contains a hardcoded demo credential and is included by the landing page. This is convenient for a local demo but not suitable for a real deployment.
- **Network egress claim:** Compose's internal network isolates running service traffic, but Docker build steps require package/image acquisition and the repo has no offline image/model provisioning workflow. Zero-egress must be validated for the actual deployment lifecycle and environment.
- **API keys and tools:** schema/helpers/config exist, but API key management/authentication and a general agent tool execution framework are not wired as endpoints/dispatch behavior.
- **Potential documentation drift:** `rules.md` and `prd.md` state the desired contract; when they differ from the observations above, current implementation is described here as code reality.

## 10. Security and operational controls visible in code

- JWT bearer authentication, bcrypt (configured cost 12), role checks and organisation-scoped database queries.
- Configurable CORS allowlist, security response headers, HSTS header, global no-store error response, SlowAPI limits for task/upload/export, failed-login tracking.
- Upload MIME allowlist and content checks, bounded document uploads, sanitized names, PDF page/time limits.
- SQLAlchemy bind parameters for values and validated/quoted tenant schema names where dynamic identifiers are needed.
- Local model HTTP calls use timeouts and circuit breakers; embedding dimension and non-zero vector are checked.
- SQL audit triggers block row updates and deletes; hash chain is serialized per org with an advisory lock.

These controls are implementation features, not a substitute for deployment review: configure secrets, TLS, firewall policy, backups, account lifecycle and model/image supply chain for the target environment.

## 11. Tests and checks present

The repository includes `scripts/self_check.py` and pytest files covering audit concurrency, Ollama hardening, PDF hardening, and filename sanitization. `scripts/verify_audit_export.py` is an offline ledger-check utility. This documentation task did not run the checks.

## 12. Suggested orientation for future work

Start with `prd.md` for product intent, then `rules.md` for normative rules. For actual behavior, trace the corresponding router into its service, model, and configuration. The task path is `app/routers/tasks.py` → `app/services/agent.py` → `app/services/retrieval.py` → `app/verification/engine.py`; ingestion is `app/routers/ingest.py` → `app/services/ingest.py`; review/export/audit live in their similarly named router/service pairs. Schema changes need alignment among `db/init.sql`, SQLAlchemy models, and any provisioning SQL in `db/triggers.sql` / `app/services/org.py`.

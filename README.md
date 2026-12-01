# Certivane

**Sovereign, on-premise agentic AI workbench with deterministic verification, human-in-the-loop review, and tamper-evident audit logging.**

> **AI proposes; deterministic checks and a human reviewer stand between the proposal and delivery.**

![Certivane Landing Page](docs/screenshots/01-landing.png)

---

## Overview

Certivane enables organisations to ingest internal reference documents, index them into a local **Organisational Knowledge Format (OKF)** bundle + `pgvector` store, and run local LLM reasoning via **Ollama** without external data egress. Every task passes through retrieval, local synthesis, configurable verification rules, cross-user human review, and a SHA-256 hash-chained audit ledger.

### Core Capabilities

- **Multi-Tenant Isolation:** Organisation-scoped data and dynamically provisioned per-tenant `pgvector` HNSW schemas (`org_<uuid>.embeddings`), enforced across API routes and database queries.
- **Document Ingestion & OKF Knowledge Hub:** Accepts PDF, UTF-8 text, and Markdown uploads with magic-byte MIME validation, filename sanitization, PDF page/timeout caps, sentence-boundary chunking, YAML-frontmatter Markdown files, and `nomic-embed-text` embeddings.
- **Parallel Hybrid Retrieval:** Concurrently queries OKF metadata/content and `pgvector` cosine similarity, fusing results by OKF file ID with configurable boosts for `verified: true` and `high` trust-level sources.
- **Pluggable Verification Engine:** Runs configurable rules from [`config/rules.yaml`](config/rules.yaml):
  - `grounding_check` — checks answer claims against `verified: true` OKF chunks using a deterministic (`temperature: 0.0`) local LLM judge.
  - `trust_level_check` — ensures retrieved context meets trust requirements.
  - `source_validity_check` — validates cited source files against the OKF bundle.
- **Human Review Queue (Separation of Duties):** Completed outputs enter an approval queue where submitters cannot review their own tasks. Decisions (`approved` / `rejected`) are immutable and logged.
- **Tamper-Evident Audit Ledger:** Every lifecycle event (`LOGIN`, `TASK_SUBMITTED`, `RETRIEVE`, `VERIFY`, `REVIEW`, `DELIVER`, `DOCUMENT_EXPORTED`, etc.) is SHA-256 hash-chained, serialized per organisation via PostgreSQL transaction advisory locks, and protected from `UPDATE`/`DELETE` by database triggers ([`db/triggers.sql`](db/triggers.sql)).
- **Provenance-Backed Exports:** Export task bundles as **PDF**, **DOCX**, **Markdown**, **JSON**, or **CSV** (with CSV formula-injection neutralization) including execution plan, grounding sources, verification verdicts, review decision, and audit chain hash.

---

## Screenshots

### Task Workbench & Verified Task Detail

| Task Workbench | Verified Task & Grounding Inspector |
|---|---|
| ![Task Workbench](docs/screenshots/02-task-workbench.png) | ![Verified Task Detail](docs/screenshots/03-task-verification.png) |

### Knowledge Hub, Human Review Queue & Audit Trail

| Knowledge Hub | Human Review Queue (`operator1`) |
|---|---|
| ![Knowledge Hub](docs/screenshots/04-knowledge-hub.png) | ![Human Review Queue](docs/screenshots/05-review-queue.png) |

![Cryptographic Audit Trail](docs/screenshots/06-audit-trail.png)

---

## Architecture

```text
Certivane/
├── app/
│   ├── main.py                  # FastAPI entrypoint, security headers, CORS, rate limiting, static mount
│   ├── database.py              # Async SQLAlchemy engine & session lifecycle
│   ├── middleware/auth.py       # JWT authentication, role guards & org isolation
│   ├── models/                  # SQLAlchemy ORM models (Organisation, User, Task, Verification, Review, OKF, AuditLog)
│   ├── routers/                 # HTTP routes (/auth, /orgs, /ingest, /tasks, /reviews, /audit)
│   ├── services/                # Agent, retrieval, ingest, review, audit hash-chain, exports, circuit breaker
│   └── verification/            # Async verification engine & rules (grounding, trust_level, source_validity)
├── config/
│   ├── settings.py              # Pydantic environment configuration & production security validation
│   ├── rules.yaml               # Verification rule registry
│   └── tools.yaml               # Declared knowledge/vision tool metadata
├── db/
│   ├── init.sql                 # PostgreSQL + pgvector schema
│   ├── triggers.sql             # Audit immutability triggers & tenant embedding schema helper
│   └── rebuild_audit_chain.py   # Audit chain repair/rebuild utility
├── frontend/                    # Single-page workbench dashboard (HTML/CSS/vanilla JS)
├── landing/                     # Standalone static overview page with interactive hash-chain demo
├── scripts/                     # Bootstrap, core self-check, audit verification & diagnostics
└── tests/                       # Runnable hardening & concurrency checks
```

---

## Quick Start

### 1. Docker Compose (Recommended)

In [`docker-compose.yml`](docker-compose.yml), PostgreSQL (`pgvector/pgvector:pg16`) and Ollama run on an `internal: true` bridge network; only FastAPI (`:8000`) is published to the host.

1. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set strong values for `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` (e.g., `openssl rand -hex 32`).

2. **Start services:**
   ```bash
   docker compose up -d --build
   ```

3. **Pull required local Ollama models** inside the Ollama container (configured in `.env` / [`config/settings.py`](config/settings.py)):
   ```bash
   docker exec -it certivane-ollama ollama pull llama3.2
   docker exec -it certivane-ollama ollama pull nomic-embed-text
   docker exec -it certivane-ollama ollama pull moondream
   ```

4. **Bootstrap the initial organisation & demo users:**
   ```bash
   docker exec -it certivane-backend python -m scripts.bootstrap
   ```

5. Open `http://localhost:8000/dashboard.html` (or `http://localhost:8000/docs` for OpenAPI docs).

---

### 2. Local Development (Without Docker)

**Prerequisites:** Python 3.11+, PostgreSQL 16 with `pgvector`, and [Ollama](https://ollama.com/) running locally.

1. **Create a virtual environment & install dependencies:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   # source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Initialize PostgreSQL:**
   Create database `certivane` and execute [`db/init.sql`](db/init.sql) and [`db/triggers.sql`](db/triggers.sql).

3. **Configure `.env`:**
   ```bash
   cp .env.example .env
   ```
   Update `POSTGRES_HOST=localhost`, `OLLAMA_HOST=http://localhost:11434`, `POSTGRES_PASSWORD`, and `JWT_SECRET_KEY`.

4. **Pull Ollama models & bootstrap database:**
   ```bash
   ollama pull llama3.2
   ollama pull nomic-embed-text
   ollama pull moondream
   python -m scripts.bootstrap
   ```

5. **Run the server:**
   ```bash
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

> **Note on Demo Credentials:** [`scripts/bootstrap.py`](scripts/bootstrap.py) creates local demo accounts (`admin`, `operator1`, `auditor1`) under the `mrpl` organisation for development testing. Change or remove demo credentials and set `ENVIRONMENT=production` before any real deployment.

---

## Running Checks & Tests

```bash
# Offline hardening checks
python -m tests.test_ollama_hardening
python -m tests.test_pdf_hardening
python -m tests.test_sanitize_filename

# Concurrent audit chain serialization check (requires live PostgreSQL + bootstrapped org)
python -m tests.test_audit_concurrency

# Core self-check suite (requires live Ollama for rule [2/5] grounding judge)
python scripts/self_check.py

# Offline verification of exported audit ledger JSON
python scripts/verify_audit_export.py <exported_audit.json>
```

---

## Additional Documentation

- [PROJECT_NOTES.md](PROJECT_NOTES.md) — Detailed architecture map, implementation notes, and API route reference
- [prd.md](prd.md) — Product requirements document
- [rules.md](rules.md) — Security, ingestion, OKF, verification, and audit specifications

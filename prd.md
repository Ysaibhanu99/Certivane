# Certivane — Product Requirements Document

**Version:** 1.0  
**Team:** OG1  
**Organisation:** MRPL (Mangalore Refinery and Petrochemicals Limited)  
**SIH Problem Statement:** SIH26117  
**Theme:** Smart Automation  
**Track:** Software

---

## 1. Purpose

Certivane is a sovereign, on-premise agentic AI workbench. It allows an organisation to deploy AI agents that plan and act on internal knowledge — without sending any data outside the organisation's network. Every agent output is verified against known rules, reviewed by a human, and recorded in a tamper-evident audit log.

The system is designed around one principle: **trust must be proven continuously, not claimed once.**

---

## 2. Problem Being Solved

Industrial and government organisations need AI automation. However:

- Cloud AI APIs send sensitive operational data to external servers.
- Existing open-source agent frameworks have no verification layer — agents can hallucinate and no one catches it.
- There is no standard for packaging internal knowledge so AI agents can reliably read it.
- Audit trails, when they exist, are mutable logs that can be edited.

Certivane solves all four.

---

## 3. Goals

| # | Goal |
|---|------|
| G1 | All inference runs on-premise. Zero data egress. |
| G2 | Knowledge is stored in OKF (Open Knowledge Format) — human-readable, version-controlled, Git-native. |
| G3 | Agents retrieve context via Parallel Fusion (OKF + pgvector simultaneous retrieval with trust-boosted re-ranking). |
| G4 | Every agent output is verified against OKF rules before it reaches a human. |
| G5 | A human reviewer approves or rejects every agent action. AI proposes, never finalises. |
| G6 | Every event is recorded in a hash-chained audit log stored in PostgreSQL. |
| G7 | The platform is multi-org: one Docker deployment serves multiple isolated organisations. |
| G8 | Outputs can be delivered via real-time interactive chat or exported as self-authenticating enterprise documents (PDF, DOCX, Markdown, JSON, CSV) embedding cryptographic audit hashes. |

---

## 4. Non-Goals

- Certivane does not replace existing document management systems.
- Certivane does not connect to the internet under any operating condition.
- Certivane does not make autonomous decisions or take actions without human approval.
- Certivane does not store raw model weights — it pulls and manages them via Ollama.

---

## 5. User Personas

### 5.1 Org Admin
- Creates and manages the organisation's workspace within Certivane.
- Uploads knowledge documents.
- Configures which agents are available and what verification rules apply.
- Manages user access within the org.

### 5.2 Operator (End User)
- Submits tasks to the agent workbench.
- Views agent-generated plans and outputs.
- Approves or rejects outputs via the human review interface.
- Cannot modify audit records.

### 5.3 Auditor
- Read-only access to the audit log.
- Can verify hash-chain integrity at any time.
- Cannot trigger agent tasks or approve outputs.

---

## 6. Functional Requirements

### 6.1 Upload & Ingest

| ID | Requirement |
|----|-------------|
| F1.1 | The system SHALL accept PDF, plain text, and Markdown files for upload. |
| F1.2 | The ingestor SHALL parse uploaded files and split them into atomic concept chunks. |
| F1.3 | Each chunk SHALL be written as a Markdown file with YAML frontmatter to a local OKF bundle directory. |
| F1.4 | Required frontmatter fields: `type`, `title`, `source_file`, `ingested_at`, `verified: false`. |
| F1.5 | The ingestor SHALL also embed each chunk and store vectors in pgvector for RAG fallback. |

### 6.2 Knowledge Retrieval (Parallel Fusion)

| ID | Requirement |
|----|-------------|
| F2.1 | The retrieval router SHALL query OKF (keyword + link traversal) and pgvector (embedding similarity) in parallel for every request. |
| F2.2 | Results from both sources SHALL be merged by a fusion re-ranker that deduplicates identical chunks. |
| F2.3 | OKF results with `verified: true` SHALL receive a configurable score boost (default: +0.3). Results with `trust_level: high` SHALL receive an additional boost (default: +0.1). |
| F2.4 | The fusion re-ranker SHALL return the top-k merged results (default k=5), each tagged with its source (`okf`, `rag`, or `both`). |
| F2.5 | Retrieved context SHALL include its OKF frontmatter (source, trust level, verified status) regardless of retrieval path. |

### 6.3 Agent — Plan & Act

| ID | Requirement |
|----|-------------|
| F3.1 | The agent SHALL use Ollama (local model) for all reasoning. No external model API calls. |
| F3.2 | The agent SHALL produce a structured plan before acting — a list of steps with justification. |
| F3.3 | The agent SHALL NOT execute irreversible actions without human approval. |
| F3.4 | Moondream SHALL be used for any vision/image understanding tasks. |

### 6.4 Verification

| ID | Requirement |
|----|-------------|
| F4.1 | Every agent output SHALL be passed through the verification engine before reaching human review. |
| F4.2 | The verification engine SHALL check outputs against OKF rules (frontmatter trust levels, type constraints, source validity). |
| F4.3 | Verification rules SHALL be pluggable — new rules can be added without modifying core code. |
| F4.4 | Outputs that fail verification SHALL be flagged with the failing rule and reason. Flagged outputs SHALL NOT proceed to delivery without human override. |

### 6.5 Human Review

| ID | Requirement |
|----|-------------|
| F5.1 | Every verified output SHALL be presented to a human reviewer before delivery. |
| F5.2 | The reviewer SHALL see: the original task, retrieved context, agent plan, agent output, and verification result. |
| F5.3 | The reviewer SHALL approve or reject. Rejection SHALL require a reason. |
| F5.4 | No output SHALL be delivered to the operator without an explicit approve action. |

### 6.6 Audit Log

| ID | Requirement |
|----|-------------|
| F6.1 | Every system event SHALL be recorded: upload, ingest, retrieval query, agent plan, agent output, verification result, review decision, delivery. |
| F6.2 | Each log entry SHALL store: `event_type`, `actor`, `timestamp`, `payload_hash`, `previous_entry_hash`, `entry_hash`. |
| F6.3 | `entry_hash = SHA256(previous_entry_hash + event_type + actor + timestamp + payload_hash)`. |
| F6.4 | The audit log SHALL expose a verify endpoint that checks hash-chain integrity on demand. |
| F6.5 | No audit log entry SHALL be deletable or editable via the application layer. |

### 6.7 Multi-Org Isolation

| ID | Requirement |
|----|-------------|
| F7.1 | Each organisation SHALL have an isolated OKF bundle directory. |
| F7.2 | Each organisation SHALL have its own pgvector namespace (schema or table prefix). |
| F7.3 | Users of Org A SHALL NOT be able to query, read, or act on Org B's knowledge or audit log. |
| F7.4 | Org provisioning SHALL be handled by an admin API endpoint, not manual file creation. |

### 6.8 Output Generation & Self-Authenticating Documents

| ID | Requirement |
|----|-------------|
| F8.1 | The system SHALL support dual output modes: real-time interactive chat streaming and downloadable formal enterprise documents. |
| F8.2 | The system SHALL generate outputs in multiple enterprise formats: PDF, DOCX (Word), Markdown (.md), structured JSON, and CSV / Excel for tabular reports. |
| F8.3 | Every generated export document SHALL embed a tamper-evident cryptographic provenance block containing: `task_id`, `org_slug`, `timestamp`, `model_used`, `retrieved_sources`, `verification_status`, and `audit_entry_hash`. |
| F8.4 | PDF and DOCX reports SHALL include an official verification seal displaying the SHA-256 audit entry hash for offline authenticity validation against the tamper-evident audit ledger. |
| F8.5 | Operators SHALL be able to customize export sections (Executive Summary, Technical Plan & Execution Steps, Grounding Context & Source Citations, Verification Checklist, Audit Hash & Sign-off). |
| F8.6 | The system SHALL support auto-generating final reports upon Human Review approval, as well as on-demand re-export in any supported format. |

### 6.9 Frontend User Experience

| ID | Requirement |
|----|-------------|
| F9.1 | The UI SHALL be built with vanilla HTML5, CSS3, and JavaScript adhering to Stripe/Linear minimalism (clean light `#F8FAFC` slate canvas, sharp borders, dark graphite typography, responsive layout). |
| F9.2 | The UI SHALL provide role-based views dynamically tailored for Org Admin, Operator, and Auditor personas without external frontend frameworks. |
| F9.3 | The UI SHALL feature a real-time animated Agent Execution Pipeline visualizing steps: Parallel Retrieval, Trust Re-ranking, Local Synthesis, and Deterministic Verification. |
| F9.4 | The UI SHALL include a collapsible Knowledge & Grounding Inspector displaying retrieved OKF facts with green trust badges (`[TRUST: HIGH]`, `[VERIFIED: TRUE]`) and SOP citations. |
| F9.5 | The UI SHALL feature an interactive Cryptographic Hash-Chain Visualizer displaying linked SHA-256 blocks for transparent ledger verification. |
| F9.6 | The UI SHALL provide non-intrusive toast notifications for execution status, rule violations, and human review submissions. |

---

## 7. Non-Functional Requirements

| ID | Requirement |
|----|-------------|
| NF1 | Zero egress: Docker containers run on an internal-only network (`docker network create --internal`). No container SHALL have internet access. |
| NF2 | The system SHALL operate fully on CPU (no GPU required). Tested on Intel Core i5/i7 class hardware. |
| NF3 | Audit log integrity check SHALL complete in under 5 seconds for up to 10,000 entries. |
| NF4 | OKF bundles SHALL be stored as plain files, compatible with Git for version control. |
| NF5 | The system SHALL support at least 3 concurrent organisations on a single deployment. |

---

## 8. Tech Stack

| Layer | Technology |
|-------|-----------|
| API & Backend | FastAPI (Python) |
| Frontend | Vanilla HTML5 / CSS3 / ES6 JavaScript |
| Local LLM Runtime | Ollama |
| Vision Model | Moondream (via Ollama) |
| Knowledge Layer | OKF (local Markdown + YAML frontmatter) |
| Vector Search | PostgreSQL + pgvector |
| Audit Log | PostgreSQL (append-only table, hash-chained) |
| Containerisation | Docker with internal-only network |
| Document Parsing | PyMuPDF / pdfplumber |
| Document Generation | ReportLab (PDF), python-docx (DOCX) |
| Embedding Model | Ollama embedding model (e.g. nomic-embed-text) |

---

## 9. System Flow Summary

```
Upload → Ingest (OKF + pgvector) → Retrieve (OKF + RAG parallel fusion)
→ Plan & Act (Ollama agent) → Verify (OKF rules engine)
→ Human Review (approve/reject) → Deliver (Chat / Self-Authenticating Document Export)
→ Audit Log entry (Cryptographic Hash Chained)
```

Every step writes to the audit log. The audit log is the system's proof of sovereignty.

---

## 10. Out of Scope (v1.0)

- Fine-tuning or training models.
- Email or notification integrations.
- Mobile interface.
- Cloud deployment option.
- Agent-to-agent communication (multi-agent orchestration).

---

## 11. Success Criteria

| Criterion | Measure |
|-----------|---------|
| Zero egress verified | `docker inspect` confirms no container has a public network interface |
| OKF ingestion working | A PDF upload produces correctly formatted `.md` files with valid frontmatter |
| Parallel fusion retrieval working | Queries retrieve from OKF and pgvector in parallel with trust-boosted fusion re-ranking |
| Verification catches bad output | A deliberately hallucinated agent output is flagged before reaching review |
| Audit log tamper-proof | Manually editing one log row causes hash-chain verification to fail |
| Human review enforced | No output reachable in the UI without a review decision on record |
| Self-authenticating export working | Generated PDF/DOCX reports contain verifiable SHA-256 audit hashes matching the database audit ledger |
| Enterprise frontend functional | Vanilla HTML/CSS/JS interface renders the execution pipeline, knowledge inspector, and hash-chain visualizer across roles |

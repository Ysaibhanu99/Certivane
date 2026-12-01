"""
Certivane — Ingestion & OKF Processing Pipeline
Enforces:
- SEC-11: Valid MIME types (PDF, text/plain, text/markdown)
- SEC-12: Path traversal rejection
- PIPE-01: Immediate synchronous or background ingest
- PIPE-02: Max 512 tokens/chunk, never split mid-sentence
- PIPE-03: Both OKF and pgvector must succeed
- PIPE-04: Ingest audit event recorded
- OKF-01 to OKF-07: Frontmatter adherence
"""

import os
import re
import json
import uuid
import asyncio
import yaml
import httpx
from datetime import datetime, timezone
from typing import List, Dict, Any, Tuple
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import OKFFile, UploadedFile
from app.services.audit import record_audit_event
from app.services.circuit_breaker import get_breaker
from app.services.org import get_org_okf_path, get_org_schema_name
from config.settings import get_settings

settings = get_settings()

ALLOWED_MIME_TYPES = {
    "application/pdf": ".pdf",
    "text/plain": ".txt",
    "text/markdown": ".md"
}


def validate_magic_bytes(file_bytes: bytes, mime_type: str) -> None:
    """SEC-11: Verify file content matches claimed MIME type via magic bytes."""
    if mime_type == "application/pdf":
        if not file_bytes[:5] == b"%PDF-":
            raise ValueError("SEC-11: File claims to be PDF but lacks %PDF- magic header.")
    else:
        # TXT / MD: reject binary content (null bytes indicate non-text)
        if b"\x00" in file_bytes:
            raise ValueError("SEC-11: Text file contains binary null bytes — rejected.")
        try:
            file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("SEC-11: Text file is not valid UTF-8 — rejected.")


def sanitize_filename(filename: str) -> str:
    """SEC-12: Prevent path traversal, null bytes and reserved/hidden filenames."""
    if "\x00" in filename:
        raise ValueError("SEC-12: Filename contains null bytes — rejected.")
    clean = os.path.basename(filename.replace("\\", "/"))
    if clean in ("", ".", ".."):
        raise ValueError("SEC-12: Invalid or traversal filename — rejected.")
    clean = re.sub(r"[^\w\.\-\s]", "_", clean).strip()
    # Strip leading/trailing dots/spaces (Windows-invalid) after sanitising
    clean = clean.strip(". ")
    if ".." in clean:
        raise ValueError("SEC-12: Filename contains '..' path traversal segment — rejected.")
    return clean if clean else "document.txt"


def extract_text_from_file(file_bytes: bytes, mime_type: str, filename: str) -> str:
    """Extract plain text from PDF, Markdown or TXT."""
    if mime_type == "application/pdf" or filename.lower().endswith(".pdf"):
        return _extract_pdf_text(file_bytes)
    else:
        return file_bytes.decode("utf-8", errors="replace")


class PdfParseError(ValueError):
    """Raised for corrupt PDFs or parsing timeouts — maps to HTTP 422."""


class EmbeddingUnavailableError(RuntimeError):
    """Raised when Ollama cannot produce a real embedding vector.

    A zero-vector fallback must never be persisted: a zero vector has undefined
    cosine distance, so pgvector returns NaN and poisons every later similarity
    query (and the audit payload) — fail loudly instead.
    """


def _extract_pdf_text(file_bytes: bytes) -> str:
    """SEC-14: Bounded PDF parsing — page cap and lazy event-loop offload."""
    import fitz  # PyMuPDF
    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except fitz.FileDataError as e:
        raise PdfParseError("SEC-14: Malformed or corrupt PDF rejected.") from e
    try:
        if len(doc) > settings.MAX_PDF_PAGES:
            raise ValueError(
                f"SEC-14: PDF exceeds {settings.MAX_PDF_PAGES} page limit ({len(doc)} pages)."
            )
        text_parts = [page.get_text() for page in doc]
        return "\n\n".join(text_parts)
    finally:
        doc.close()


def chunk_text(text_content: str, max_chars: int = 1800) -> List[str]:
    """
    PIPE-02: Chunk text into <= 512 tokens (~1800 chars) without splitting mid-sentence.
    """
    # Regex split on sentence endings (.!?) followed by space or newline
    sentences = re.split(r'(?<=[.!?])\s+', text_content.strip())
    chunks = []
    current_chunk = []
    current_length = 0

    for sentence in sentences:
        s = sentence.strip()
        if not s:
            continue
        
        # If adding this sentence exceeds limit, push current chunk
        if current_length + len(s) > max_chars and current_chunk:
            chunks.append(" ".join(current_chunk))
            current_chunk = [s]
            current_length = len(s)
        else:
            current_chunk.append(s)
            current_length += len(s)

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks if chunks else [text_content[:max_chars]]


async def get_ollama_embedding(text_to_embed: str) -> List[float]:
    """Fetch 768-dimensional embedding from Ollama nomic-embed-text with a circuit breaker.

    Raises EmbeddingUnavailableError rather than returning a zero vector, which
    would silently corrupt pgvector cosine similarity with NaN.
    """
    breaker = get_breaker("embeddings")
    if not breaker.allow_request():
        raise EmbeddingUnavailableError("Embedding circuit breaker is open.")

    url = f"{settings.OLLAMA_HOST}/api/embeddings"
    payload = {
        "model": settings.OLLAMA_EMBED_MODEL,
        "prompt": text_to_embed
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            raise ValueError(f"HTTP {resp.status_code}")
        data = resp.json()
        vector = data.get("embedding") if isinstance(data, dict) else None
        if not isinstance(vector, list) or len(vector) != 768:
            raise ValueError("response missing a 768-dimensional 'embedding'")
        vector = [float(v) for v in vector]
        if not any(vector):
            raise ValueError("response embedding is an all-zero vector")
    except (httpx.HTTPError, TypeError, ValueError) as e:
        breaker.record_failure()
        raise EmbeddingUnavailableError(f"Embedding unavailable: {e}") from e

    breaker.record_success()
    return vector


async def process_and_ingest_file(
    db: AsyncSession,
    org_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    actor_username: str,
    original_name: str,
    file_bytes: bytes,
    mime_type: str,
    doc_type: str = "concept"
) -> Tuple[UploadedFile, int]:
    """
    Execute full Ingest Pipeline:
    1. Parse text & validate MIME
    2. Chunk text
    3. Generate OKF Markdown files with YAML frontmatter
    4. Generate embeddings and store in pgvector (org_{org_id}.embeddings)
    5. Ensure atomic completion (PIPE-03)
    6. Record audit event (PIPE-04)
    """
    if mime_type not in ALLOWED_MIME_TYPES:
        raise ValueError(f"SEC-11: Unsupported MIME type '{mime_type}'. Accepted: {list(ALLOWED_MIME_TYPES.keys())}")
    validate_magic_bytes(file_bytes, mime_type)

    safe_name = sanitize_filename(original_name)
    okf_root = get_org_okf_path(org_id)
    os.makedirs(okf_root, exist_ok=True)

    # Track uploaded file in DB
    upload_record = UploadedFile(
        org_id=org_id,
        uploaded_by=uploaded_by,
        original_name=safe_name,
        mime_type=mime_type,
        file_size_bytes=len(file_bytes),
        ingest_status="processing"
    )
    db.add(upload_record)
    await db.flush()

    try:
        # Parse in a worker thread so a bloated PDF can't stall the event loop
        if mime_type == "application/pdf" or safe_name.lower().endswith(".pdf"):
            try:
                raw_text = await asyncio.wait_for(
                    asyncio.to_thread(_extract_pdf_text, file_bytes),
                    timeout=settings.PDF_PARSE_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError as e:
                raise PdfParseError(
                    f"SEC-14: PDF parsing exceeded {settings.PDF_PARSE_TIMEOUT_SECONDS}s timeout — rejected."
                ) from e
        else:
            raw_text = extract_text_from_file(file_bytes, mime_type, safe_name)
        chunks = chunk_text(raw_text, max_chars=1800)
        now_iso = datetime.now(timezone.utc).isoformat()
        schema_name = get_org_schema_name(org_id)

        chunk_count = len(chunks)
        category_dir = os.path.join(okf_root, f"{doc_type}s")
        os.makedirs(category_dir, exist_ok=True)

        for idx, chunk_text_content in enumerate(chunks):
            chunk_slug = f"{re.sub(r'[^a-zA-Z0-9]', '_', safe_name).lower()}_chunk_{idx+1}"
            okf_rel_path = f"{doc_type}s/{chunk_slug}.md"
            okf_full_path = os.path.join(okf_root, okf_rel_path)

            title = f"{safe_name} - Chunk {idx + 1}"
            frontmatter = {
                "type": doc_type,
                "title": title,
                "source_file": safe_name,
                "ingested_at": now_iso,
                "verified": False,
                "tags": [doc_type, safe_name.split(".")[0]],
                "trust_level": "medium"
            }

            # Write OKF Markdown file
            yaml_block = yaml.dump(frontmatter, sort_keys=False)
            file_body = f"---\n{yaml_block}---\n\n{chunk_text_content}\n"
            with open(okf_full_path, "w", encoding="utf-8") as f:
                f.write(file_body)

            # Insert OKF DB record
            okf_entry = OKFFile(
                org_id=org_id,
                file_path=okf_rel_path,
                type=doc_type,
                title=title,
                source_file=safe_name,
                tags=[doc_type, safe_name.split(".")[0]],
                trust_level="medium",
                verified=False
            )
            db.add(okf_entry)
            await db.flush()

            # Generate embedding & store in pgvector table
            vector = await get_ollama_embedding(chunk_text_content)
            vector_str = f"[{','.join(str(v) for v in vector)}]"
            
            insert_query = text(f"""
                INSERT INTO {schema_name}.embeddings (okf_file_id, chunk_index, content, embedding, metadata)
                VALUES (:okf_file_id, :chunk_index, :content, CAST(:vector AS vector), CAST(:metadata AS jsonb))
            """)
            await db.execute(insert_query, {
                "okf_file_id": okf_entry.id,
                "chunk_index": idx,
                "content": chunk_text_content,
                "vector": vector_str,
                "metadata": json.dumps({"source": safe_name, "type": doc_type})
            })

        upload_record.ingest_status = "completed"
        upload_record.chunk_count = chunk_count

        # PIPE-04: Ingest event to audit log
        await record_audit_event(
            db=db,
            event_type="INGEST",
            actor=actor_username,
            org_id=org_id,
            payload={
                "source_file": safe_name,
                "chunk_count": chunk_count,
                "file_size": len(file_bytes),
                "doc_type": doc_type
            }
        )

        return upload_record, chunk_count

    except Exception as e:
        upload_record.ingest_status = "failed"
        upload_record.error_message = str(e)
        await db.flush()
        raise e

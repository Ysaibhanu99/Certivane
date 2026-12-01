"""
Certivane — Retrieval Router (Parallel Fusion)
Enforces:
- PIPE-05: Parallel execution of OKF and pgvector (RAG)
- PIPE-06: OKF keyword/tag lookup + pgvector cosine similarity
- PIPE-07: Trust score boosting (+0.3 for verified: true, +0.1 for high trust)
- PIPE-08: Deduplication and source tagging ('okf', 'rag', or 'both')
- PIPE-09: Mandatory RETRIEVAL audit logging
"""

import asyncio
import math
import os
import uuid
from typing import List, Dict, Any, Optional
from sqlalchemy import text, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import OKFFile
from app.services.ingest import get_ollama_embedding
from app.services.audit import record_audit_event
from app.services.org import get_org_okf_path
from config.settings import get_settings

settings = get_settings()


async def search_okf(
    db: AsyncSession,
    org_id: uuid.UUID,
    query_text: str,
    limit: int = 10
) -> List[Dict[str, Any]]:
    """
    Query OKF files via title keyword, tags match, and reading contents from markdown.
    """
    keywords = [w.strip().lower() for w in query_text.split() if len(w.strip()) > 2]
    if not keywords:
        return []

    # Search OKF database index
    conditions = []
    for kw in keywords[:5]:
        conditions.append(OKFFile.title.ilike(f"%{kw}%"))
        conditions.append(OKFFile.tags.any(kw))

    stmt = (
        select(OKFFile)
        .where(OKFFile.org_id == org_id, or_(*conditions))
        .limit(limit)
    )
    result = await db.execute(stmt)
    okf_records = result.scalars().all()

    results = []
    okf_root = get_org_okf_path(org_id)

    for rec in okf_records:
        full_path = os.path.join(okf_root, rec.file_path)
        content = ""
        if os.path.exists(full_path):
            try:
                with open(full_path, "r", encoding="utf-8") as f:
                    file_text = f.read()
                    # Strip yaml frontmatter
                    parts = file_text.split("---", 2)
                    content = parts[2].strip() if len(parts) >= 3 else file_text
            except Exception:
                content = rec.title

        # Base keyword overlap score
        matches = sum(1 for kw in keywords if kw in rec.title.lower() or kw in content.lower())
        base_score = min(1.0, 0.4 + (matches * 0.15))

        results.append({
            "okf_file_id": str(rec.id),
            "title": rec.title,
            "type": rec.type,
            "file_path": rec.file_path,
            "source_file": rec.source_file,
            "trust_level": rec.trust_level,
            "verified": rec.verified,
            "content": content[:1000],  # preview
            "base_score": base_score,
            "source": "okf"
        })

    return results


async def search_pgvector(
    db: AsyncSession,
    org_id: uuid.UUID,
    query_text: str,
    limit: int = 10
) -> List[Dict[str, Any]]:
    """
    Query pgvector embeddings table in org_{org_id} schema using cosine distance.
    """
    schema_name = f"org_{str(org_id).replace('-', '_')}"

    search_sql = text(f"""
        SELECT 
            e.id,
            e.okf_file_id,
            e.chunk_index,
            e.content,
            1 - (e.embedding <=> CAST(:qvec AS vector)) AS similarity,
            o.title,
            o.type,
            o.file_path,
            o.source_file,
            o.trust_level,
            o.verified
        FROM {schema_name}.embeddings e
        JOIN okf_files o ON o.id = e.okf_file_id
        WHERE o.org_id = :org_id
        ORDER BY similarity DESC
        LIMIT :limit
    """)

    try:
        query_vector = await get_ollama_embedding(query_text)
        vector_str = f"[{','.join(str(v) for v in query_vector)}]"
        res = await db.execute(search_sql, {
            "qvec": vector_str,
            "org_id": org_id,
            "limit": limit
        })
        rows = res.fetchall()
    except Exception:
        # RAG is best-effort: an unavailable embedder degrades to OKF-only fusion
        # rather than aborting the task.
        return []

    results = []
    for r in rows:
        sim = float(r.similarity) if r.similarity is not None else 0.5
        # A zero/degenerate stored vector yields NaN cosine distance — no signal.
        if not math.isfinite(sim):
            continue
        results.append({
            "okf_file_id": str(r.okf_file_id),
            "title": r.title,
            "type": r.type,
            "file_path": r.file_path,
            "source_file": r.source_file,
            "trust_level": r.trust_level,
            "verified": r.verified,
            "content": r.content,
            "base_score": sim,
            "source": "rag"
        })
    return results


def fuse_and_rerank(
    okf_results: List[Dict[str, Any]],
    rag_results: List[Dict[str, Any]],
    top_k: int = 5
) -> List[Dict[str, Any]]:
    """
    PIPE-07 & PIPE-08:
    - Deduplicate chunks present in both OKF and RAG
    - Apply +0.3 boost for verified: true, +0.1 for trust_level: high
    - Tag as 'okf', 'rag', or 'both'
    - Return sorted top-k
    """
    merged_map: Dict[str, Dict[str, Any]] = {}

    # Score floor (pre-boost): a below-floor hit is noise. Gibberish queries
    # otherwise retrieve the same chunks as real ones, so the agent is fed an
    # irrelevant context and either fabricates or refuses.
    okf_results = [r for r in okf_results if r["base_score"] >= settings.RETRIEVAL_SCORE_FLOOR]
    rag_results = [r for r in rag_results if r["base_score"] >= settings.RETRIEVAL_SCORE_FLOOR]

    # 1. Process OKF hits
    for item in okf_results:
        key = item["okf_file_id"]
        score = item["base_score"]
        if item.get("verified"):
            score += settings.OKF_VERIFIED_BOOST
        if item.get("trust_level") == "high":
            score += settings.OKF_HIGH_TRUST_BOOST
        
        merged_map[key] = {
            **item,
            "score": round(score, 4),
            "source": "okf"
        }

    # 2. Process RAG hits & deduplicate
    for item in rag_results:
        key = item["okf_file_id"]
        score = item["base_score"]
        if item.get("verified"):
            score += settings.OKF_VERIFIED_BOOST
        if item.get("trust_level") == "high":
            score += settings.OKF_HIGH_TRUST_BOOST

        if key in merged_map:
            # Hit by both! Boost confidence and label as 'both'
            merged_map[key]["score"] = round(max(merged_map[key]["score"], score) + 0.1, 4)
            merged_map[key]["source"] = "both"
            # prefer full chunk content from pgvector if longer
            if len(item["content"]) > len(merged_map[key]["content"]):
                merged_map[key]["content"] = item["content"]
        else:
            merged_map[key] = {
                **item,
                "score": round(score, 4),
                "source": "rag"
            }

    # Sort descending by final score
    ranked = sorted(merged_map.values(), key=lambda x: x["score"], reverse=True)
    return ranked[:top_k]


async def parallel_fusion_retrieval(
    db: AsyncSession,
    org_id: uuid.UUID,
    actor_username: str,
    query_text: str,
    top_k: Optional[int] = None
) -> Dict[str, Any]:
    """
    Execute Parallel Fusion Retrieval:
    1. Query OKF & pgvector in parallel via asyncio.gather (PIPE-05)
    2. Fuse & rerank with trust boost (PIPE-07, PIPE-08)
    3. Audit log retrieval query (PIPE-09)
    """
    k = top_k or settings.RETRIEVAL_TOP_K

    # Run in parallel
    okf_task = search_okf(db, org_id, query_text, limit=k*2)
    rag_task = search_pgvector(db, org_id, query_text, limit=k*2)
    okf_hits, rag_hits = await asyncio.gather(okf_task, rag_task)

    fused = fuse_and_rerank(okf_hits, rag_hits, top_k=k)

    # PIPE-09: Log retrieval event to audit log
    await record_audit_event(
        db=db,
        event_type="RETRIEVE",
        actor=actor_username,
        org_id=org_id,
        payload={
            "query": query_text,
            "sources_queried": ["okf", "rag"],
            "okf_result_count": len(okf_hits),
            "rag_result_count": len(rag_hits),
            "fused_result_count": len(fused),
            "chunks_returned": [
                {
                    "title": c["title"],
                    "source": c["source"],
                    "score": c["score"],
                    "verified": c["verified"],
                    "trust_level": c["trust_level"]
                }
                for c in fused
            ]
        }
    )

    return {
        "query": query_text,
        "okf_result_count": len(okf_hits),
        "rag_result_count": len(rag_hits),
        "fused_result_count": len(fused),
        "chunks": fused
    }

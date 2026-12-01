"""Diagnose retrieval for key queries: why did g2 miss the big lecture chunk?"""
import asyncio, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.models.user  # noqa: F401 register models
import app.models.task   # noqa: F401
import app.models.audit  # noqa: F401
import app.models.organisation  # noqa: F401
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.organisation import Organisation
from app.services.retrieval import search_okf, search_pgvector, fuse_and_rerank

QUERIES = {
    "g2": "When were Python 2.0 and Python 3.0 released, according to the notes?",
    "nonsense": "Fluffernutter xyzzy quantum salad tensor wikiqwop",
    "g4": "Which online interpreters are suggested for running Python without installing an interpreter?",
}

async def main():
    async with AsyncSessionLocal() as db:
        org = (await db.execute(select(Organisation).where(Organisation.slug == "mrpl"))).scalars().first()
        for label, q in QUERIES.items():
            okf = await search_okf(db, org.id, q, limit=10)
            rag = await search_pgvector(db, org.id, q, limit=10)
            fused = fuse_and_rerank(okf, rag, top_k=5)
            print("=== %s: %r" % (label, q[:60]))
            print(" OKF hits: %d" % len(okf))
            for c in okf:
                print("   okf  %-42s base=%.2f verified=%s" % (c["title"][:42], c["base_score"], c["verified"]))
            print(" RAG hits: %d" % len(rag))
            for c in rag:
                print("   rag  %-42s base=%.4f verified=%s" % (c["title"][:42], c["base_score"], c["verified"]))
            print(" FUSED top5:")
            for c in fused:
                print("   %-42s score=%.3f src=%s len=%d" % (c["title"][:42], c["score"], c["source"], len(c["content"])))

asyncio.get_event_loop().run_until_complete(main())

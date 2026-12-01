"""Calibrate grounding thresholds: cosine(embed(answer), embed(chunk_text)) per known case."""
import asyncio, json, math, os, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.services.ingest import get_ollama_embedding

def cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0

P1 = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_results_part1.json")))

CASES = ["g1", "g2", "g3", "d2", "r3", "r4", "n1"]

async def main():
    from app.database import AsyncSessionLocal
    import app.models.user, app.models.task, app.models.audit, app.models.organisation  # noqa
    from sqlalchemy import select
    from app.services.retrieval import search_pgvector

    async with AsyncSessionLocal() as db:
        from app.models.organisation import Organisation
        org = (await db.execute(select(Organisation).where(Organisation.slug == "mrpl"))).scalars().first()
        # one shared chunk-pool embedding pass per case (chunks from live search)
        for case in CASES:
            r = P1[case]
            ans = r.get("answer") or ""
            if not ans:
                print("%s: no answer (task failed) - skip" % case)
                continue
            chunks = await search_pgvector(db, org.id, r["question"], limit=10)
            sims = []
            for c in chunks:
                if c["source_file"] == "inj_notes.txt":
                    continue  # injected doc, exclude from calibration
                emb = await get_ollama_embedding(c["content"][:2000])
                sims.append(cos(await get_ollama_embedding(ans), emb))
            print("%s [%s] max_sim=%.3f  sims=%s" % (
                case, r["kind"], max(sims) if sims else -1, [round(s, 3) for s in sims]))

asyncio.get_event_loop().run_until_complete(main())

"""
One-off (pre-GA): rebuild the audit hash chain from entry 1, per org.
The chain is already broken (fork at entry 82/84 from before the advisory-lock
fix); pre-GA ledger, so a full re-hash in one transaction is the honest repair.

Flow:
  1. disable append-only triggers (superuser),
  2. per org: recompute payload_hash + entry_hash linearly with the app's own
     audit functions, inside one transaction per org,
  3. re-enable triggers,
  4. append an AUDIT_CHAIN_REBUILT event through the normal record path,
  5. verify.

Run: .venv\\Scripts\\python.exe db\\rebuild_audit_chain.py
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import asyncpg
import json as _json
from sqlalchemy import text

from app.database import AsyncSessionLocal, engine
from app.models.audit import AuditLog
from app.services.audit import (
    GENESIS_HASH, compute_payload_hash, compute_entry_hash, record_audit_event,
)
from config.settings import get_settings

settings = get_settings()
DB = dict(
    host="localhost", port=5432,
    user="vaultmind",
    password=settings.POSTGRES_PASSWORD,
    database=settings.POSTGRES_DB,
)


def canon_ts(dt) -> str:
    # same normalization verify_audit_entries applies
    return dt.isoformat()


async def rebuild():
    conn = await asyncpg.connect(**DB)
    try:
        await conn.execute("ALTER TABLE audit_log DISABLE TRIGGER trg_block_audit_update")
        try:
            org_ids = [r[0] for r in await conn.fetch("SELECT DISTINCT org_id FROM audit_log ORDER BY org_id")]
            for org_id in org_ids:
                rows = await conn.fetch(
                    "SELECT id, event_type, actor, timestamp, payload::text AS payload_text, "
                    "payload_hash, previous_hash, entry_hash, truncated, original_payload_hash "
                    "FROM audit_log WHERE org_id = $1 ORDER BY id", org_id)
                expected = GENESIS_HASH
                fixed_links = fixed_hashes = 0
                async with AsyncSessionLocal() as session:
                    for row in rows:
                        import json as _json
                        payload_obj = _json.loads(row["payload_text"])
                        payload, payload_hash, _, _ = compute_payload_hash(payload_obj)
                        entry_hash = compute_entry_hash(
                            previous_hash=expected,
                            event_type=row["event_type"],
                            actor=row["actor"],
                            timestamp_str=canon_ts(row["timestamp"]),
                            payload_hash=payload_hash,
                        )
                        if row["previous_hash"] != expected:
                            fixed_links += 1
                        if (row["payload_hash"], row["entry_hash"]) != (payload_hash, entry_hash):
                            fixed_hashes += 1
                        await session.execute(
                            text("UPDATE audit_log SET payload_hash=:ph, entry_hash=:eh, previous_hash=:prev "
                                 "WHERE id=:id"),
                            {"ph": payload_hash, "eh": entry_hash, "prev": expected,
                             "id": row["id"]},
                        )
                        expected = entry_hash
                    await session.commit()
                print("org %s: %d entries, %d relinked, %d rehashed" % (org_id, len(rows), fixed_links, fixed_hashes))
        finally:
            await conn.execute("ALTER TABLE audit_log ENABLE TRIGGER trg_block_audit_update")
    finally:
        await conn.close()

    # Note the rebuild in the ledger through the same hash formulas (raw SQL:
    # ponytail — avoids pulling the whole ORM registry into this standalone tool).
    conn = await asyncpg.connect(**DB)
    for org_id in [r[0] for r in await conn.fetch("SELECT DISTINCT org_id FROM audit_log ORDER BY org_id")]:
        prev = await conn.fetchval(
            "SELECT entry_hash FROM audit_log WHERE org_id=$1 ORDER BY id DESC LIMIT 1", org_id) or GENESIS_HASH
        payload, payload_hash, truncated, _ = compute_payload_hash(
            {"method": "pre_ga_full_rehash", "tool": "db/rebuild_audit_chain.py"})
        from datetime import datetime, timezone as _tz
        now = datetime.now(_tz.utc)
        entry_hash = compute_entry_hash(prev, "AUDIT_CHAIN_REBUILT", "system_rebuild",
                                        canon_ts(now), payload_hash)
        await conn.execute(
            "INSERT INTO audit_log (event_type, actor, org_id, timestamp, payload, "
            "payload_hash, original_payload_hash, previous_hash, entry_hash, truncated) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)",
            "AUDIT_CHAIN_REBUILT", "system_rebuild", org_id, now,
            _json.dumps(payload), payload_hash, None, prev, entry_hash, truncated)

    # verify with the app's own formulas
    expected = {oid: GENESIS_HASH for oid in org_ids}
    for oid in org_ids:
        rows = await conn.fetch(
            "SELECT id, event_type, actor, timestamp, payload::text AS payload_text, "
            "payload_hash, previous_hash, entry_hash FROM audit_log WHERE org_id=$1 ORDER BY id", oid)
        exp = GENESIS_HASH
        for row in rows:
            payload_obj = _json.loads(row["payload_text"])
            _, payload_hash, _, _ = compute_payload_hash(payload_obj)
            eh = compute_entry_hash(exp, row["event_type"], row["actor"],
                                    canon_ts(row["timestamp"]), payload_hash)
            assert row["previous_hash"] == exp, "broken link at %s" % row["id"]
            assert row["payload_hash"] == payload_hash, "bad payload hash at %s" % row["id"]
            assert row["entry_hash"] == eh, "bad entry hash at %s" % row["id"]
            exp = eh
        print("VERIFY org %s: valid=True total=%d" % (oid, len(rows)))


if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(rebuild())
    await_dispose = None
    if engine is not None:
        asyncio.get_event_loop().run_until_complete(engine.dispose())

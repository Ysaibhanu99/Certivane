"""Runnable check for AUDIT-03 concurrency: concurrent appends must not fork the chain.

Requires a live PostgreSQL with a bootstrapped org (scripts/bootstrap.py).
Run: python -m tests.test_audit_concurrency
"""

import asyncio

from sqlalchemy import select, func

from app.database import AsyncSessionLocal
import app.models.user  # noqa: F401  resolve ORM relationships
import app.models.task  # noqa: F401
from app.models.organisation import Organisation
from app.models.audit import AuditLog
from app.services.audit import record_audit_event

WRITERS = 8


async def _write(org_id, i):
    async with AsyncSessionLocal() as session:
        await record_audit_event(session, "LOGIN", f"racer{i}", org_id, {"n": i})
        await session.commit()


async def main():
    async with AsyncSessionLocal() as db:
        org = (await db.execute(select(Organisation).limit(1))).scalars().first()
        if org is None:
            print("SKIP: no org bootstrapped (run scripts/bootstrap.py first)")
            return
        before = (await db.execute(select(func.max(AuditLog.id)))).scalar_one() or 0

    await asyncio.gather(*[_write(org.id, i) for i in range(WRITERS)])

    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(AuditLog).where(AuditLog.id > before).order_by(AuditLog.id)
            )
        ).scalars().all()

    assert len(rows) == WRITERS, f"expected {WRITERS} new entries, got {len(rows)}"
    previous_hashes = [r.previous_hash for r in rows]
    assert len(set(previous_hashes)) == len(rows), "fork: two entries share a previous_hash"
    assert all(
        rows[i].previous_hash == rows[i - 1].entry_hash for i in range(1, len(rows))
    ), "entries are not linearly chained"

    print(f"AUDIT-03: {WRITERS} concurrent appends serialised into one linear chain")


if __name__ == "__main__":
    asyncio.run(main())

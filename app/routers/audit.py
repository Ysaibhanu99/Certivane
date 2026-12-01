"""
Certivane — Audit Log Router
Enforces:
- AUDIT-05: /audit/verify endpoint for chain integrity verification
- AUDIT-06: Queryable by org_id, event_type, actor, timestamp range
- Restricted to auditor and org_admin roles
"""

import uuid
from typing import Optional, List
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.audit import AuditLog
from app.schemas.api import AuditEntryResponse, AuditVerifyResponse
from app.services.audit import verify_audit_chain
from app.middleware.auth import get_current_user, require_role

router = APIRouter(prefix="/audit", tags=["Audit Log"])


@router.get("", response_model=List[AuditEntryResponse])
@router.get("/entries", response_model=List[AuditEntryResponse])
async def query_audit_log(
    event_type: Optional[str] = Query(None, description="Filter by event type"),
    actor: Optional[str] = Query(None, description="Filter by actor username"),
    start_time: Optional[datetime] = Query(None, description="Start of time range (ISO 8601)"),
    end_time: Optional[datetime] = Query(None, description="End of time range (ISO 8601)"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_role(["auditor", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    AUDIT-06: Query audit log entries filtered by event_type, actor, and timestamp range.
    Full-text search on payload is not exposed (AUDIT-06).
    """
    conditions = [AuditLog.org_id == current_user.org_id]

    if event_type:
        conditions.append(AuditLog.event_type == event_type)
    if actor:
        conditions.append(AuditLog.actor == actor)
    if start_time:
        conditions.append(AuditLog.timestamp >= start_time)
    if end_time:
        conditions.append(AuditLog.timestamp <= end_time)

    stmt = (
        select(AuditLog)
        .where(and_(*conditions))
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/verify", response_model=AuditVerifyResponse)
async def verify_chain(
    current_user: User = Depends(require_role(["auditor", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    AUDIT-05: Recalculate every entry's hash from scratch and report any mismatch.
    Available to auditor and org_admin roles only.
    """
    is_valid, total, broken_id, message = await verify_audit_chain(db, current_user.org_id)
    return AuditVerifyResponse(
        valid=is_valid,
        total_entries=total,
        first_broken_entry_id=broken_id,
        message=message
    )


@router.get("/stats")
async def audit_stats(
    current_user: User = Depends(require_role(["auditor", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Return summary statistics of audit log for the organisation."""
    from sqlalchemy import func, text

    # Total entries
    total_stmt = select(func.count(AuditLog.id)).where(AuditLog.org_id == current_user.org_id)
    total = (await db.execute(total_stmt)).scalar() or 0

    # Breakdown by event type
    breakdown_stmt = (
        select(AuditLog.event_type, func.count(AuditLog.id))
        .where(AuditLog.org_id == current_user.org_id)
        .group_by(AuditLog.event_type)
        .order_by(func.count(AuditLog.id).desc())
    )
    breakdown_res = await db.execute(breakdown_stmt)
    breakdown = {row[0]: row[1] for row in breakdown_res.fetchall()}

    # Latest entry timestamp
    latest_stmt = (
        select(AuditLog.timestamp)
        .where(AuditLog.org_id == current_user.org_id)
        .order_by(AuditLog.id.desc())
        .limit(1)
    )
    latest = (await db.execute(latest_stmt)).scalar()

    return {
        "total_entries": total,
        "event_breakdown": breakdown,
        "latest_entry_at": latest,
        "org_id": str(current_user.org_id)
    }

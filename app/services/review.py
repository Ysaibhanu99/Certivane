"""
Certivane — Human Review & Delivery Pipeline
Enforces:
- PIPE-20: Hard barrier — no output delivered without explicit review
- PIPE-22: Approval flow
- PIPE-23: Rejection with mandatory reason
- PIPE-24: Prevention of self-review
- PIPE-25: Append-only audit record of decisions
- PIPE-26 / PIPE-28: Delivery state and DELIVER audit event
"""

import uuid
from typing import Optional, Dict, Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException, status

from app.models.task import Review, AgentTask, VerificationResult
from app.models.user import User
from app.services.audit import record_audit_event


async def submit_human_review(
    db: AsyncSession,
    task_id: uuid.UUID,
    reviewer: User,
    decision: str,
    rejection_reason: Optional[str] = None,
    override_reason: Optional[str] = None
) -> Review:
    """
    Process human review decision:
    - Enforce PIPE-24: Reviewer != Task Submitter
    - Enforce PIPE-23: Rejection reason required if rejected
    - Enforce PIPE-18: Override reason required if overriding a FAIL verification
    - Record REVIEW and DELIVER audit logs
    """
    # 1. Fetch Task
    task_stmt = select(AgentTask).where(AgentTask.id == task_id, AgentTask.org_id == reviewer.org_id)
    task_res = await db.execute(task_stmt)
    task = task_res.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found in this organisation.")

    # PIPE-24: A reviewer cannot review their own submitted tasks
    if task.submitted_by == reviewer.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PIPE-24: Separation of duties violation — reviewers cannot review their own submitted tasks."
        )

    # Check if already reviewed
    rev_stmt = select(Review).where(Review.task_id == task_id)
    existing_rev = (await db.execute(rev_stmt)).scalar_one_or_none()
    if existing_rev:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PIPE-25: Task has already been reviewed. Review decisions are immutable."
        )

    # Check verification status
    v_stmt = select(VerificationResult).where(VerificationResult.task_id == task_id)
    v_res = (await db.execute(v_stmt)).scalar_one_or_none()

    if decision == "rejected" and not rejection_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PIPE-23: Rejection requires a documented reason."
        )

    if decision == "approved" and v_res and v_res.overall_result == "FAIL" and not override_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PIPE-18: Verification FAILED for this task. Human override reason is required to approve."
        )

    # Create Review Record
    review = Review(
        task_id=task_id,
        org_id=reviewer.org_id,
        reviewer_id=reviewer.id,
        decision=decision,
        rejection_reason=rejection_reason,
        override_reason=override_reason
    )
    db.add(review)
    await db.flush()

    # Log Review Decision (PIPE-25)
    await record_audit_event(
        db=db,
        event_type="REVIEW",
        actor=reviewer.username,
        org_id=reviewer.org_id,
        payload={
            "task_id": str(task_id),
            "reviewer_id": str(reviewer.id),
            "decision": decision,
            "rejection_reason": rejection_reason,
            "override_reason": override_reason,
            "verification_status": v_res.overall_result if v_res else "NOT_VERIFIED"
        }
    )

    # If approved, deliver (PIPE-26, PIPE-28)
    if decision == "approved":
        await record_audit_event(
            db=db,
            event_type="DELIVER",
            actor=reviewer.username,
            org_id=reviewer.org_id,
            payload={
                "task_id": str(task_id),
                "recipient_operator_id": str(task.submitted_by),
                "status": "delivered_to_operator_ui"
            }
        )

    return review

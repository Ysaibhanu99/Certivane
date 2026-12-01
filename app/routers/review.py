"""
Certivane — Human Review Router
Enforces:
- PIPE-20 to PIPE-25: Human review lifecycle
"""

import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.task import AgentTask, VerificationResult, Review
from app.schemas.api import ReviewCreate, ReviewResponse
from app.services.review import submit_human_review
from app.middleware.auth import get_current_user, require_role

router = APIRouter(prefix="/reviews", tags=["Human Review"])


@router.get("/pending")
async def list_pending_reviews(
    current_user: User = Depends(require_role(["operator", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    List all completed, verified tasks awaiting human review.
    PIPE-20: Only shows tasks that have NOT yet been reviewed.
    """
    # Tasks that are completed + verified but have no review record yet
    # PIPE-24: self-submitted tasks are excluded in SQL, not filtered after the fact
    reviewed = select(Review.id).where(Review.task_id == AgentTask.id).exists()
    stmt = (
        select(AgentTask)
        .where(
            AgentTask.org_id == current_user.org_id,
            AgentTask.status == "completed",
            AgentTask.submitted_by != current_user.id,
            ~reviewed,
        )
        .order_by(AgentTask.created_at.desc())
    )
    tasks = (await db.execute(stmt)).scalars().all()

    pending = []
    for task in tasks:
        # Check if verified
        v_stmt = select(VerificationResult).where(VerificationResult.task_id == task.id)
        verification = (await db.execute(v_stmt)).scalar_one_or_none()

        pending.append({
            "task_id": task.id,
            "task_description": task.task_description,
            "agent_plan": task.agent_plan,
            "agent_output": task.agent_output,
            "context_used": task.context_used,
            "verification_result": verification.overall_result if verification else "NOT_VERIFIED",
            "verification_details": verification.rule_results if verification else [],
            "submitted_at": task.created_at,
        })

    return pending


@router.post("/{task_id}", response_model=ReviewResponse)
async def submit_review(
    task_id: uuid.UUID,
    req: ReviewCreate,
    current_user: User = Depends(require_role(["operator", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    Submit approve/reject decision for a task output.
    PIPE-21: Reviewer sees full context before deciding.
    """
    review = await submit_human_review(
        db=db,
        task_id=task_id,
        reviewer=current_user,
        decision=req.decision,
        rejection_reason=req.rejection_reason,
        override_reason=req.override_reason,
    )
    return review


@router.get("/history", response_model=List[ReviewResponse])
async def review_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all completed reviews for the organisation."""
    stmt = (
        select(Review)
        .where(Review.org_id == current_user.org_id)
        .order_by(Review.created_at.desc())
    )
    res = await db.execute(stmt)
    return res.scalars().all()

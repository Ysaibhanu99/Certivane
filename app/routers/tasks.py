"""
Certivane — Agent Tasks Router
Enforces:
- F3.1 to F3.4: Agent lifecycle
- PIPE-10 to PIPE-14: Execution rules
- F8.1 to F8.6: Output generation & export
"""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status, Form, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import base64

from app.database import get_db
from app.models.user import User
from app.models.task import AgentTask, VerificationResult, Review
from app.schemas.api import TaskCreate, TaskResponse
from app.services.agent import execute_agent_task
from app.services.audit import record_audit_event
from app.services.output_generator import (
    generate_export, ExportSections, SUPPORTED_FORMATS,
)
from app.verification.engine import run_verification_engine
from app.middleware.auth import get_current_user, require_role
from app.rate_limit import limiter

router = APIRouter(prefix="/tasks", tags=["Agent Tasks"])


@router.post("", response_model=TaskResponse)
@limiter.limit("10/minute")
async def create_task(
    request: Request,
    req: TaskCreate,
    current_user: User = Depends(require_role(["operator", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Submit a new task to the agent workbench."""
    # Create task record
    task = AgentTask(
        org_id=current_user.org_id,
        submitted_by=current_user.id,
        task_description=req.task_description,
        status="pending"
    )
    db.add(task)
    await db.flush()

    # Audit event for task submission
    await record_audit_event(
        db=db,
        event_type="TASK_SUBMITTED",
        actor=current_user.username,
        org_id=current_user.org_id,
        payload={"task_id": str(task.id), "description_preview": req.task_description[:200]}
    )

    # Execute agent (Plan & Act)
    task = await execute_agent_task(
        db=db,
        task_id=task.id,
        org_id=current_user.org_id,
        task_description=req.task_description,
        actor_username=current_user.username
    )

    # If agent completed successfully, run verification (PIPE-15: mandatory)
    if task.status == "completed":
        await run_verification_engine(
            db=db,
            task=task,
            actor_username=current_user.username
        )

    return task


@router.post("/with-image", response_model=TaskResponse)
async def create_task_with_image(
    task_description: str = Form(..., min_length=10, max_length=5000),
    image: UploadFile = File(...),
    current_user: User = Depends(require_role(["operator", "org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Submit a task with an attached image for Moondream vision analysis (PIPE-14)."""
    image_bytes = await image.read()
    image_b64 = base64.b64encode(image_bytes).decode("utf-8")

    task = AgentTask(
        org_id=current_user.org_id,
        submitted_by=current_user.id,
        task_description=task_description,
        status="pending"
    )
    db.add(task)
    await db.flush()

    await record_audit_event(
        db=db,
        event_type="TASK_SUBMITTED",
        actor=current_user.username,
        org_id=current_user.org_id,
        payload={"task_id": str(task.id), "has_image": True, "description_preview": task_description[:200]}
    )

    task = await execute_agent_task(
        db=db,
        task_id=task.id,
        org_id=current_user.org_id,
        task_description=task_description,
        actor_username=current_user.username,
        image_base64=image_b64
    )

    if task.status == "completed":
        await run_verification_engine(db=db, task=task, actor_username=current_user.username)

    return task


@router.get("", response_model=List[TaskResponse])
async def list_tasks(
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all tasks for the current user's organisation."""
    stmt = select(AgentTask).where(AgentTask.org_id == current_user.org_id)
    if status_filter:
        stmt = stmt.where(AgentTask.status == status_filter)
    stmt = stmt.order_by(AgentTask.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get details of a specific task."""
    stmt = select(AgentTask).where(AgentTask.id == task_id, AgentTask.org_id == current_user.org_id)
    task = (await db.execute(stmt)).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task


@router.get("/{task_id}/verification")
async def get_task_verification(
    task_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get verification result for a task."""
    stmt = select(VerificationResult).where(
        VerificationResult.task_id == task_id,
        VerificationResult.org_id == current_user.org_id
    )
    v = (await db.execute(stmt)).scalar_one_or_none()
    if not v:
        raise HTTPException(status_code=404, detail="Verification result not found.")
    return {
        "id": v.id,
        "task_id": v.task_id,
        "overall_result": v.overall_result,
        "rule_results": v.rule_results,
        "created_at": v.created_at
    }


@router.get("/{task_id}/review")
async def get_task_review(
    task_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get review decision for a task (PIPE-20 check: was this output reviewed?)."""
    stmt = select(Review).where(Review.task_id == task_id, Review.org_id == current_user.org_id)
    r = (await db.execute(stmt)).scalar_one_or_none()
    if not r:
        return {"reviewed": False, "message": "PIPE-20: This output has not been reviewed yet."}
    return {
        "reviewed": True,
        "id": r.id,
        "decision": r.decision,
        "reviewer_id": r.reviewer_id,
        "rejection_reason": r.rejection_reason,
        "override_reason": r.override_reason,
        "created_at": r.created_at
    }


@router.get("/{task_id}/export")
@limiter.limit("20/minute")
async def export_task(
    request: Request,
    task_id: uuid.UUID,
    fmt: str = Query("pdf", description="Export format: pdf, docx, markdown, json, csv"),
    include_plan: bool = Query(True),
    include_context: bool = Query(True),
    include_verification: bool = Query(True),
    current_user: User = Depends(require_role(["operator", "org_admin", "auditor"])),
    db: AsyncSession = Depends(get_db),
):
    """
    F8.1–F8.6: Export a task as a self-authenticating document.
    The downloaded file embeds a cryptographic provenance block
    so it can be verified offline against the audit ledger.
    """
    if fmt not in SUPPORTED_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{fmt}'. Use: {', '.join(sorted(SUPPORTED_FORMATS))}",
        )

    sections = ExportSections(
        plan_steps=include_plan,
        grounding_context=include_context,
        verification_checklist=include_verification,
    )

    try:
        content, mime_type, filename = await generate_export(
            db=db, task_id=task_id, org_id=current_user.org_id,
            fmt=fmt, sections=sections,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    # Audit the export event
    await record_audit_event(
        db=db,
        event_type="DOCUMENT_EXPORTED",
        actor=current_user.username,
        org_id=current_user.org_id,
        payload={"task_id": str(task_id), "format": fmt, "filename": filename},
    )
    await db.commit()

    return Response(
        content=content,
        media_type=mime_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


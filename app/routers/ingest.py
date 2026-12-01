"""
Certivane — Ingest & OKF Knowledge Router
Enforces:
- F1.1 to F1.5: Upload, parsing, chunking, embedding
- OKF-05 & OKF-06: Verification & trust level setting by org_admin
"""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.task import OKFFile, UploadedFile
from app.schemas.api import UploadResponse
from app.services.ingest import process_and_ingest_file, PdfParseError
from app.services.audit import record_audit_event
from app.middleware.auth import get_current_user, require_role, verify_org_access
from app.rate_limit import limiter
from config.settings import get_settings

settings = get_settings()

router = APIRouter(prefix="/ingest", tags=["Knowledge Ingestion"])


@router.post("/upload", response_model=UploadResponse)
@limiter.limit("5/minute")
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    doc_type: str = Form("concept"),
    current_user: User = Depends(require_role(["org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    Upload a document (PDF, TXT, MD) and immediately ingest into OKF + pgvector.
    """
    # Stream upload in chunks and enforce size limit (SEC-04)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)  # 64 KB chunks
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB upload limit."
            )
        chunks.append(chunk)
    contents = b"".join(chunks)
    mime = file.content_type or "text/plain"

    try:
        record, count = await process_and_ingest_file(
            db=db,
            org_id=current_user.org_id,
            uploaded_by=current_user.id,
            actor_username=current_user.username,
            original_name=file.filename or "uploaded_file.txt",
            file_bytes=contents,
            mime_type=mime,
            doc_type=doc_type
        )
        return record
    except PdfParseError as pe:
        raise HTTPException(status_code=422, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(e)}")


@router.get("/files", response_model=List[UploadResponse])
@router.get("/uploads", response_model=List[UploadResponse])
async def list_uploaded_files(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all uploaded documents for the organisation."""
    stmt = select(UploadedFile).where(UploadedFile.org_id == current_user.org_id).order_by(UploadedFile.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()


@router.get("/okf")
async def list_okf_files(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all OKF concept chunks and their verification status."""
    stmt = select(OKFFile).where(OKFFile.org_id == current_user.org_id).order_by(OKFFile.ingested_at.desc())
    res = await db.execute(stmt)
    files = res.scalars().all()
    return [
        {
            "id": f.id,
            "title": f.title,
            "type": f.type,
            "source_file": f.source_file,
            "tags": f.tags,
            "trust_level": f.trust_level,
            "verified": f.verified,
            "file_path": f.file_path,
            "ingested_at": f.ingested_at
        }
        for f in files
    ]


@router.post("/okf/{file_id}/verify")
async def toggle_okf_verification(
    file_id: uuid.UUID,
    verified: bool = Form(True),
    trust_level: Optional[str] = Form(None),
    current_user: User = Depends(require_role(["org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """
    OKF-05 & OKF-06:
    Mark an OKF knowledge file as manually verified or adjust trust level (org_admin only).
    """
    stmt = select(OKFFile).where(OKFFile.id == file_id, OKFFile.org_id == current_user.org_id)
    rec = (await db.execute(stmt)).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="OKF file not found.")

    rec.verified = verified
    if trust_level in ["low", "medium", "high"]:
        rec.trust_level = trust_level

    await db.flush()

    # Log verification toggle in audit log
    await record_audit_event(
        db=db,
        event_type="OKF_VERIFIED" if verified else "OKF_UNVERIFIED",
        actor=current_user.username,
        org_id=current_user.org_id,
        payload={
            "file_id": str(file_id),
            "title": rec.title,
            "verified": verified,
            "trust_level": rec.trust_level
        }
    )

    return {"status": "success", "file_id": file_id, "verified": verified, "trust_level": rec.trust_level}

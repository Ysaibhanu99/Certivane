"""
Certivane — Organisations & Users Management Router
Enforces:
- ORG-01 to ORG-05
"""

import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.organisation import Organisation
from app.models.user import User
from app.schemas.api import OrgCreate, OrgResponse, UserCreate, UserResponse
from app.services.org import provision_organisation
from app.services.auth import hash_password
from app.services.audit import record_audit_event
from app.middleware.auth import get_current_user, require_role, verify_org_access

router = APIRouter(prefix="/orgs", tags=["Organisations"])


@router.post("", response_model=OrgResponse)
async def create_organisation(
    req: OrgCreate,
    current_user: User = Depends(require_role(["org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """ORG-05: Provision a new organisation tenant."""
    # Check duplicate
    stmt = select(Organisation).where(
        (Organisation.name == req.name) | (Organisation.slug == req.slug)
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Organisation name or slug already in use.")

    org = await provision_organisation(
        db=db,
        name=req.name,
        slug=req.slug,
        admin_actor=current_user.username,
        system_prompt=req.system_prompt or ""
    )
    return org


@router.get("", response_model=List[OrgResponse])
async def list_organisations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List accessible organisations (filtered by user's org)."""
    stmt = select(Organisation).where(Organisation.id == current_user.org_id)
    res = await db.execute(stmt)
    return res.scalars().all()


@router.post("/{org_id}/users", response_model=UserResponse)
async def create_org_user(
    org_id: uuid.UUID,
    req: UserCreate,
    current_user: User = Depends(require_role(["org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Create a new user within the organisation."""
    await verify_org_access(org_id, current_user)

    # Check duplicate username/email
    stmt = select(User).where(
        (User.org_id == org_id) &
        ((User.username == req.username) | (User.email == req.email))
    )
    if (await db.execute(stmt)).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username or email already registered in this organisation.")

    new_user = User(
        org_id=org_id,
        username=req.username,
        email=req.email,
        password_hash=hash_password(req.password),
        role=req.role
    )
    db.add(new_user)
    await db.flush()

    await record_audit_event(
        db=db,
        event_type="USER_CREATED",
        actor=current_user.username,
        org_id=org_id,
        payload={"username": req.username, "role": req.role, "email": req.email}
    )

    return new_user


@router.get("/{org_id}/users", response_model=List[UserResponse])
async def list_org_users(
    org_id: uuid.UUID,
    current_user: User = Depends(require_role(["org_admin"])),
    db: AsyncSession = Depends(get_db)
):
    """List all users within the organisation."""
    await verify_org_access(org_id, current_user)
    stmt = select(User).where(User.org_id == org_id)
    res = await db.execute(stmt)
    return res.scalars().all()

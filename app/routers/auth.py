"""
Certivane — Authentication Router
Enforces:
- SEC-06 to SEC-10
"""

import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.organisation import Organisation
from app.schemas.api import LoginRequest, LoginResponse, UserResponse
from app.services.auth import verify_password, create_access_token
from app.services.audit import record_audit_event
from app.middleware.auth import check_login_rate_limit, get_current_user
from config.settings import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


@router.post("/login", response_model=LoginResponse)
async def login(
    req: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Authenticate user with rate limiting (SEC-09) and issue 8hr JWT (SEC-07)."""
    client_ip = request.client.host if request.client else "127.0.0.1"

    # Enforce Rate Limiting (SEC-09)
    await check_login_rate_limit(client_ip, db)

    # Find Organisation
    org_stmt = select(Organisation).where(Organisation.slug == req.org_slug, Organisation.is_active == True)
    org_res = await db.execute(org_stmt)
    org = org_res.scalar_one_or_none()

    if not org:
        # Record failed attempt. ponytail: get_db rolls back on exception, so the
        # failed-attempt row must be committed before raising or SEC-09 never counts.
        await db.execute(text("INSERT INTO login_attempts (ip_address, success) VALUES (:ip, FALSE)"), {"ip": client_ip})
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid organisation or credentials.")

    # Find User
    user_stmt = select(User).where(
        User.org_id == org.id,
        User.username == req.username,
        User.is_active == True
    )
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()

    if not user or not verify_password(req.password, user.password_hash):
        await db.execute(text("INSERT INTO login_attempts (ip_address, success) VALUES (:ip, FALSE)"), {"ip": client_ip})
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid organisation or credentials.")

    # Record successful attempt
    await db.execute(text("INSERT INTO login_attempts (ip_address, success) VALUES (:ip, TRUE)"), {"ip": client_ip})

    token_data = {
        "sub": str(user.id),
        "username": user.username,
        "org_id": str(user.org_id),
        "role": user.role
    }
    access_token = create_access_token(token_data)

    # Log Login Audit Event
    await record_audit_event(
        db=db,
        event_type="LOGIN",
        actor=user.username,
        org_id=user.org_id,
        payload={"ip": client_ip, "role": user.role}
    )

    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.JWT_EXPIRY_HOURS * 3600,
        user_id=user.id,
        org_id=user.org_id,
        role=user.role
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return profile of authenticated user."""
    return current_user

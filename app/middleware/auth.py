"""
Certivane — Auth & Org Isolation Dependencies / Middleware
Enforces:
- SEC-06: Valid JWT required for protected endpoints
- ORG-04: Cross-org access blocked with HTTP 403
- ORG-05: Org provisioning admin-only checks
- SEC-09: Login rate limiting verification
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import Depends, HTTPException, Security, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.organisation import Organisation
from app.services.auth import decode_access_token
from config.settings import get_settings

security = HTTPBearer()
settings = get_settings()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security),
    db: AsyncSession = Depends(get_db)
) -> User:
    """Validate JWT token and retrieve active user."""
    token = credentials.credentials
    try:
        payload = decode_access_token(token)
        user_id_str: str = payload.get("sub")
        org_id_str: str = payload.get("org_id")
        if not user_id_str or not org_id_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload: missing sub or org_id"
            )
        user_id = uuid.UUID(user_id_str)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )

    stmt = select(User).where(User.id == user_id, User.is_active == True)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive"
        )
    return user


def require_role(allowed_roles: List[str]):
    """Role-based access control dependency."""
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Requires one of roles {allowed_roles}, your role is '{current_user.role}'"
            )
        return current_user
    return role_checker


async def verify_org_access(
    org_id: uuid.UUID,
    current_user: User = Depends(get_current_user)
) -> None:
    """
    ORG-04: A user authenticated under Org A SHALL receive a 403
    for any endpoint that serves Org B's data, even if they guess the URL.
    """
    if current_user.org_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ORG-04: Cross-organisation access is strictly forbidden."
        )


async def check_login_rate_limit(
    ip_address: str,
    db: AsyncSession
) -> None:
    """
    SEC-09: Failed login attempts rate-limited (5 attempts per 10 minutes per IP).
    """
    from sqlalchemy import text
    ten_minutes_ago = datetime.now(timezone.utc) - timedelta(minutes=settings.LOGIN_WINDOW_MINUTES)
    
    query = text("""
        SELECT COUNT(*) FROM login_attempts
        WHERE ip_address = :ip AND attempted_at >= :window_start AND success = FALSE
    """)
    result = await db.execute(query, {"ip": ip_address, "window_start": ten_minutes_ago})
    failed_count = result.scalar() or 0

    if failed_count >= settings.LOGIN_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"SEC-09: Too many failed login attempts. Try again in {settings.LOGIN_WINDOW_MINUTES} minutes."
        )

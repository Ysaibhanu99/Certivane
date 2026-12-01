"""
Certivane — FastAPI Application Entry Point

SEC-04: This is the single exposed entrypoint.
All client access flows through this container.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from config.settings import get_settings
from app.rate_limit import limiter
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler
from slowapi.middleware import SlowAPIMiddleware

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    # ── Startup ──
    settings.validate_security()

    from app.database import engine, Base
    from app.models.organisation import Organisation
    from app.models.user import User
    from app.models.audit import AuditLog
    from app.models.task import AgentTask, VerificationResult, Review, OKFFile, UploadedFile

    # Note: Tables are created via init.sql in Docker.
    # This is a fallback for local dev without Docker.
    # async with engine.begin() as conn:
    #     await conn.run_sync(Base.metadata.create_all)

    print(f"[Certivane] v{settings.RULES_VERSION} — Sovereign AI Workbench started")
    print(f"[Certivane] Ollama endpoint: {settings.OLLAMA_HOST}")
    print(f"[Certivane] Database: {settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}")

    yield

    # ── Shutdown ──
    from app.database import engine
    await engine.dispose()
    print("[Certivane] Shutdown complete.")


# ── Application Factory ──
app = FastAPI(
    title="Certivane",
    description="Sovereign, on-premise agentic AI workbench with trust verification and tamper-evident audit logging.",
    version=settings.RULES_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── Rate Limiting (slowapi) ──
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)


# ── CORS (internal only, permissive for same-host frontend) ──
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Security Headers Middleware (SEC-05, SEC-12) ──
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none';"
        )
        return response

app.add_middleware(SecurityHeadersMiddleware)


# ── Health Check (SEC-06 exemption: no auth required) ──
@app.get("/health", tags=["System"])
async def health_check():
    return {
        "status": "healthy",
        "service": "Certivane",
        "version": settings.RULES_VERSION,
    }


# ── Register Routers ──
from app.routers.auth import router as auth_router
from app.routers.orgs import router as orgs_router
from app.routers.ingest import router as ingest_router
from app.routers.tasks import router as tasks_router
from app.routers.review import router as review_router
from app.routers.audit import router as audit_router

app.include_router(auth_router)
app.include_router(orgs_router)
app.include_router(ingest_router)
app.include_router(tasks_router)
app.include_router(review_router)
app.include_router(audit_router)


# ── Serve Frontend Static Files ──
# Mounted last so API routes take priority. html=True serves index.html at /
import os
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


# ── Global Exception Handler ──
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # SEC-14: Agent prompts and outputs SHALL not be cached externally
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "Internal server error",
            "type": type(exc).__name__,
        },
        headers={"Cache-Control": "no-store"},
    )

"""
Certivane — Pydantic Schemas for API request/response validation
"""

from datetime import datetime
from typing import Optional, List, Union, Any
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field


# ─── Auth ───────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    org_slug: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: UUID
    org_id: UUID
    role: str

class TokenPayload(BaseModel):
    sub: str        # user_id
    org_id: str
    role: str
    exp: int


# ─── Organisation ──────────────────────────────────────────────

class OrgCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    slug: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    system_prompt: Optional[str] = ""

class OrgResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    is_active: bool
    max_users: int
    created_at: datetime

    class Config:
        from_attributes = True


# ─── User ───────────────────────────────────────────────────────

class UserCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8)
    role: str = Field(..., pattern=r"^(org_admin|operator|auditor)$")

class UserResponse(BaseModel):
    id: UUID
    org_id: UUID
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Agent Task ─────────────────────────────────────────────────

class TaskCreate(BaseModel):
    task_description: str = Field(..., min_length=10, max_length=5000)

class PlanStep(BaseModel):
    step_number: int
    action: str
    justification: str
    expected_output: str

class TaskResponse(BaseModel):
    id: UUID
    org_id: UUID
    submitted_by: UUID
    task_description: str
    status: str
    agent_plan: Optional[Union[dict, list, Any]] = None
    agent_output: Optional[str] = None
    context_used: Optional[Union[dict, list, Any]] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


# ─── Verification ──────────────────────────────────────────────

class RuleResult(BaseModel):
    rule_id: str
    result: str  # PASS or FAIL
    reason: Optional[str] = None

class VerificationResponse(BaseModel):
    id: UUID
    task_id: UUID
    overall_result: str
    rule_results: List[RuleResult]
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Review ─────────────────────────────────────────────────────

class ReviewCreate(BaseModel):
    decision: str = Field(..., pattern=r"^(approved|rejected)$")
    rejection_reason: Optional[str] = None
    override_reason: Optional[str] = None

class ReviewResponse(BaseModel):
    id: UUID
    task_id: UUID
    reviewer_id: UUID
    decision: str
    rejection_reason: Optional[str] = None
    override_reason: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Audit ──────────────────────────────────────────────────────

class AuditEntryResponse(BaseModel):
    id: int
    event_type: str
    actor: str
    org_id: UUID
    timestamp: datetime
    payload: dict
    payload_hash: str
    original_payload_hash: Optional[str] = None
    previous_hash: str
    entry_hash: str
    truncated: bool

    class Config:
        from_attributes = True

class AuditVerifyResponse(BaseModel):
    valid: bool
    total_entries: int
    first_broken_entry_id: Optional[int] = None
    message: str


# ─── Upload ─────────────────────────────────────────────────────

class UploadResponse(BaseModel):
    id: UUID
    original_name: str
    mime_type: str
    file_size_bytes: int
    ingest_status: str
    chunk_count: int
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Retrieval ──────────────────────────────────────────────────

class RetrievedChunk(BaseModel):
    content: str
    source: str         # "okf", "rag", or "both"
    file_path: str
    title: str
    type: str
    trust_level: str
    verified: bool
    score: float
    source_file: str

class RetrievalResponse(BaseModel):
    query: str
    okf_result_count: int
    rag_result_count: int
    fused_result_count: int
    chunks: List[RetrievedChunk]

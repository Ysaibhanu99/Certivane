"""
Certivane — Audit Log Model
AUDIT-01: Append-only (DB trigger blocks UPDATE/DELETE)
AUDIT-02: Full entry schema with hash chain
AUDIT-03: entry_hash = SHA256(previous_hash || event_type || actor || timestamp || payload_hash)
"""

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, BigInteger, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    event_type = Column(String(50), nullable=False)
    actor = Column(String(255), nullable=False)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organisations.id"), nullable=False)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    payload = Column(JSONB, nullable=False, default={})
    payload_hash = Column(String(64), nullable=False)
    # SHA-256 of the original FULL payload, stored before truncation (evidence binding)
    original_payload_hash = Column(String(64), nullable=True)
    previous_hash = Column(String(64), nullable=False)
    entry_hash = Column(String(64), nullable=False)
    truncated = Column(Boolean, default=False, nullable=False)

    def __repr__(self):
        return f"<AuditLog(id={self.id}, event='{self.event_type}', actor='{self.actor}')>"

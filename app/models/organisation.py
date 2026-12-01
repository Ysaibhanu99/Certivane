"""
Certivane — Organisation Model
"""

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, Integer, Text, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base


class Organisation(Base):
    __tablename__ = "organisations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), unique=True, nullable=False)
    slug = Column(String(100), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    is_active = Column(Boolean, default=True, nullable=False)
    max_users = Column(Integer, default=50, nullable=False)
    max_okf_size_gb = Column(Integer, default=2, nullable=False)
    max_agent_tasks = Column(Integer, default=3, nullable=False)
    system_prompt = Column(Text, default="")

    # Relationships
    users = relationship("User", back_populates="organisation", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Organisation(name='{self.name}', slug='{self.slug}')>"

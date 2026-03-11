import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text
from sqlalchemy.dialects.postgresql import UUID
from app.db.base import Base


class AIJob(Base):
    __tablename__ = "ai_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id = Column(String, index=True, nullable=False)  # Celery task id
    job_type = Column(String, nullable=False)  # e.g. character_portraits, character_photo
    status = Column(String, default="PENDING")  # PENDING, STARTED, SUCCESS, FAILURE
    creator_id = Column(String, nullable=True)
    character_id = Column(String, nullable=True)

    payload = Column(Text, nullable=True)  # JSON as string (simple for now)
    result = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

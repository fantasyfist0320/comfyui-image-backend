import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, Integer
from sqlalchemy.dialects.postgresql import UUID
from app.db.base import Base


class AIRun(Base):
    """Audit log for each AI reply request. Provides idempotency via request_id."""
    __tablename__ = "ai_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(String, unique=True, index=True, nullable=False)
    conversation_id = Column(String, index=True, nullable=False)
    creator_id = Column(String, index=True, nullable=False)
    fan_id = Column(String, index=True, nullable=False)

    decision = Column(String, nullable=False)  
    risk_level = Column(String, nullable=False)  
    intent = Column(String, nullable=False)  

    request_payload = Column(Text, nullable=True)  
    response_payload = Column(Text, nullable=True) 

    model_used = Column(String, nullable=True)
    tokens_used = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)


class FanMemory(Base):
    """Per-fan memory storage for personalization."""
    __tablename__ = "fan_memories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    creator_id = Column(String, index=True, nullable=False)
    fan_id = Column(String, index=True, nullable=False)

    facts = Column(Text, nullable=True)  # JSON: learned facts about fan
    preferences = Column(Text, nullable=True)  # JSON: communication preferences
    open_loops = Column(Text, nullable=True)  # JSON: unresolved topics/promises

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ConversationSummary(Base):
    """Rolling summaries per conversation to maintain context."""
    __tablename__ = "conversation_summaries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(String, unique=True, index=True, nullable=False)
    creator_id = Column(String, index=True, nullable=False)
    fan_id = Column(String, index=True, nullable=False)

    rolling_summary = Column(Text, nullable=True)  # Condensed conversation history
    message_count = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

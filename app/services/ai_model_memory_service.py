"""
AI Model Memory Service

CRUD for per-(model, fan) memories and per-conversation summaries.
Mirrors MemoryService but scoped exclusively to AI model chats.
"""

import json
import logging
from typing import Optional
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models.ai_model import AIModelFanMemory, AIModelConversationSummary

logger = logging.getLogger(__name__)


class AIModelMemoryService:

    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Fan Memory
    # ------------------------------------------------------------------

    def get_fan_memory(self, model_id: str, fan_id: str) -> Optional[dict]:
        """Return the fan's accumulated memory for this model, or None."""
        record = self.db.query(AIModelFanMemory).filter(
            AIModelFanMemory.model_id == model_id,
            AIModelFanMemory.fan_id == fan_id,
        ).first()

        if not record:
            return None

        return {
            "facts": record.facts or {},
            "preferences": record.preferences or {},
            "open_loops": record.open_loops or [],
            "total_messages": record.total_messages,
        }

    def update_fan_memory(
        self,
        model_id: str,
        fan_id: str,
        facts_patch: Optional[dict] = None,
    ) -> None:
        """Merge new facts into existing fan memory. Creates record if missing."""
        record = self.db.query(AIModelFanMemory).filter(
            AIModelFanMemory.model_id == model_id,
            AIModelFanMemory.fan_id == fan_id,
        ).first()

        if not record:
            record = AIModelFanMemory(
                model_id=model_id,
                fan_id=fan_id,
                facts={},
                preferences={},
                open_loops=[],
                total_messages=0,
            )
            self.db.add(record)

        if facts_patch:
            merged = dict(record.facts or {})
            merged.update(facts_patch)
            record.facts = merged

        record.total_messages = (record.total_messages or 0) + 1
        record.updated_at = datetime.utcnow()
        self.db.commit()

    def update_open_loops(
        self,
        model_id: str,
        fan_id: str,
        open_loops_patch: list,
    ) -> None:
        """Replace open loops with the newly extracted list."""
        record = self.db.query(AIModelFanMemory).filter(
            AIModelFanMemory.model_id == model_id,
            AIModelFanMemory.fan_id == fan_id,
        ).first()

        if not record:
            return

        record.open_loops = open_loops_patch
        record.updated_at = datetime.utcnow()
        self.db.commit()

    # ------------------------------------------------------------------
    # Conversation Summary
    # ------------------------------------------------------------------

    def get_conversation_summary(self, conversation_id: str) -> Optional[str]:
        """Return the rolling summary text for a conversation, or None."""
        record = self.db.query(AIModelConversationSummary).filter(
            AIModelConversationSummary.conversation_id == conversation_id
        ).first()
        return record.rolling_summary if record else None

    def update_conversation_summary(
        self,
        conversation_id: str,
        model_id: str,
        fan_id: str,
        rolling_summary: str,
        last_intent: Optional[str] = None,
    ) -> None:
        """Upsert the conversation summary."""
        record = self.db.query(AIModelConversationSummary).filter(
            AIModelConversationSummary.conversation_id == conversation_id
        ).first()

        if not record:
            record = AIModelConversationSummary(
                conversation_id=conversation_id,
                model_id=model_id,
                fan_id=fan_id,
                rolling_summary=rolling_summary,
                message_count=1,
                last_intent=last_intent,
            )
            self.db.add(record)
        else:
            record.rolling_summary = rolling_summary
            record.message_count = (record.message_count or 0) + 1
            record.last_intent = last_intent or record.last_intent
            record.updated_at = datetime.utcnow()

        self.db.commit()

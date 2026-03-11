import json
from typing import Optional, List
from sqlalchemy.orm import Session

from app.db.models.chat_memory import FanMemory, ConversationSummary


class MemoryService:
    """
    Service for managing fan memory and conversation summaries.
    Uses simple JSON storage in PostgreSQL.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_fan_memory(self, creator_id: str, fan_id: str) -> Optional[dict]:
        """
        Retrieve fan memory for a creator-fan pair.

        Returns dict with keys: facts, preferences, open_loops
        """
        memory = self.db.query(FanMemory).filter(
            FanMemory.creator_id == creator_id,
            FanMemory.fan_id == fan_id
        ).first()

        if not memory:
            return None

        return {
            "facts": self._parse_json(memory.facts, {}),
            "preferences": self._parse_json(memory.preferences, {}),
            "open_loops": self._parse_json(memory.open_loops, [])
        }

    def get_or_create_fan_memory(self, creator_id: str, fan_id: str) -> FanMemory:
        """Get existing fan memory or create a new one."""
        memory = self.db.query(FanMemory).filter(
            FanMemory.creator_id == creator_id,
            FanMemory.fan_id == fan_id
        ).first()

        if not memory:
            memory = FanMemory(
                creator_id=creator_id,
                fan_id=fan_id,
                facts=json.dumps({}),
                preferences=json.dumps({}),
                open_loops=json.dumps([])
            )
            self.db.add(memory)
            self.db.commit()
            self.db.refresh(memory)

        return memory

    def update_fan_memory(
        self,
        creator_id: str,
        fan_id: str,
        memory_patch: Optional[dict]
    ) -> None:
        """
        Update fan memory with a patch.

        memory_patch can contain:
        - facts: dict to merge with existing facts
        - preferences: dict to merge with existing preferences
        - open_loops: list to replace open loops
        """
        if not memory_patch:
            return

        memory = self.get_or_create_fan_memory(creator_id, fan_id)

        if "facts" in memory_patch:
            existing_facts = self._parse_json(memory.facts, {})
            existing_facts.update(memory_patch["facts"])
            memory.facts = json.dumps(existing_facts)

        if "preferences" in memory_patch:
            existing_prefs = self._parse_json(memory.preferences, {})
            existing_prefs.update(memory_patch["preferences"])
            memory.preferences = json.dumps(existing_prefs)

        if "open_loops" in memory_patch:
            memory.open_loops = json.dumps(memory_patch["open_loops"])

        self.db.commit()

    def get_conversation_summary(self, conversation_id: str) -> Optional[str]:
        """Get the rolling summary for a conversation."""
        summary = self.db.query(ConversationSummary).filter(
            ConversationSummary.conversation_id == conversation_id
        ).first()

        return summary.rolling_summary if summary else None

    def get_or_create_conversation_summary(
        self,
        conversation_id: str,
        creator_id: str,
        fan_id: str
    ) -> ConversationSummary:
        """Get existing conversation summary or create a new one."""
        summary = self.db.query(ConversationSummary).filter(
            ConversationSummary.conversation_id == conversation_id
        ).first()

        if not summary:
            summary = ConversationSummary(
                conversation_id=conversation_id,
                creator_id=creator_id,
                fan_id=fan_id,
                rolling_summary="",
                message_count=0
            )
            self.db.add(summary)
            self.db.commit()
            self.db.refresh(summary)

        return summary

    def update_conversation_summary(
        self,
        conversation_id: str,
        creator_id: str,
        fan_id: str,
        new_summary: Optional[str],
        increment_count: int = 1
    ) -> None:
        """Update the rolling summary for a conversation."""
        summary = self.get_or_create_conversation_summary(
            conversation_id, creator_id, fan_id
        )

        if new_summary is not None:
            summary.rolling_summary = new_summary

        summary.message_count += increment_count
        self.db.commit()

    def update_open_loops(
        self,
        creator_id: str,
        fan_id: str,
        open_loops_patch: Optional[List[str]]
    ) -> None:
        """Update open loops for a fan."""
        if open_loops_patch is None:
            return

        memory = self.get_or_create_fan_memory(creator_id, fan_id)
        memory.open_loops = json.dumps(open_loops_patch)
        self.db.commit()

    @staticmethod
    def _parse_json(json_str: Optional[str], default):
        """Safely parse JSON string, returning default on failure."""
        if not json_str:
            return default
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            return default

"""AI Reply Handler - Core business logic for processing AI reply requests."""

import asyncio
import json
import time
import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.db.models.chat_memory import AIRun
from app.db.schemas.ai_reply import (
    AIReplyRequest,
    AIReplyResponse,
    AIMessage,
    HandoffInfo,
    MemoryUpdates,
    AuditInfo,
)
from app.integrations.xai.chat_service import GrokChatService
from app.services.memory_service import MemoryService

logger = logging.getLogger(__name__)


class AIReplyHandler:
    """
    Handles AI reply processing logic.

    This handler can be used by both the HTTP endpoint and RPC consumer.
    """

    def __init__(self, db: Session):
        self.db = db
        self.chat_service = GrokChatService()
        self.memory_service = MemoryService(db)

    async def process_request(
        self,
        payload: AIReplyRequest,
        raw_request: Optional[str] = None
    ) -> AIReplyResponse:
        """
        Process an AI reply request and return the response.

        Args:
            payload: The validated AIReplyRequest
            raw_request: Optional raw request string for audit logging

        Returns:
            AIReplyResponse with the AI decision and generated messages
        """
        start_time = time.time()

        # Check idempotency - return cached response if same request_id
        existing_run = self.db.query(AIRun).filter(
            AIRun.request_id == payload.request_id
        ).first()

        if existing_run and existing_run.response_payload:
            logger.info(f"Returning cached response for request_id={payload.request_id}")
            cached_response = json.loads(existing_run.response_payload)
            return AIReplyResponse.model_validate(cached_response)

        # Check if AI is enabled
        if not payload.mode.ai_enabled:
            return self._create_noop_response(payload, raw_request, start_time)

        # Process the AI request
        try:
            response = await self._process_ai_request(payload, raw_request, start_time)
            return response
        except Exception as e:
            logger.error(f"Error processing AI request: {e}", exc_info=True)
            raise

    async def _process_ai_request(
        self,
        payload: AIReplyRequest,
        raw_request: Optional[str],
        start_time: float
    ) -> AIReplyResponse:
        """Process the AI request through the LLM pipeline."""

        # Retrieve memory context
        fan_memory = self.memory_service.get_fan_memory(
            payload.creator_id, payload.fan_id
        )
        rolling_summary = self.memory_service.get_conversation_summary(
            payload.conversation_id
        )

        # LLM Call #1: Classify intent
        recent_messages_dict = [msg.model_dump() for msg in payload.recent_messages]
        intent = await self.chat_service.classify_intent(
            payload.trigger_message.text,
            recent_messages_dict
        )

        # LLM Call #2: Generate reply
        policy_dict = payload.policy.model_dump()
        fan_meta_dict = payload.fan_meta.model_dump()

        messages = await self.chat_service.generate_reply(
            trigger_message=payload.trigger_message.text,
            intent=intent,
            recent_messages=recent_messages_dict,
            persona=payload.creator_ai_settings.persona_description,
            fan_memory=fan_memory,
            rolling_summary=rolling_summary,
            fan_meta=fan_meta_dict,
            policy=policy_dict
        )

        # Combine all message texts for risk assessment
        combined_reply = " ".join(m["text"] for m in messages)

        # LLM Calls #3 + #4 in parallel (independent of each other)
        risk_task = self.chat_service.assess_risk(
            payload.trigger_message.text,
            combined_reply,
            policy_dict
        )
        memory_task = self.chat_service.extract_memory_updates(
            fan_message=payload.trigger_message.text,
            ai_reply=combined_reply,
            recent_messages=recent_messages_dict,
            existing_summary=rolling_summary,
            existing_fan_memory=fan_memory,
        )
        risk_level, memory_result = await asyncio.gather(risk_task, memory_task)

        # Determine if handoff is needed
        should_handoff, handoff_reason = await self.chat_service.should_handoff(
            intent, risk_level, payload.trigger_message.text
        )

        # Determine final decision
        decision = await self.chat_service.determine_decision(
            intent, risk_level, should_handoff
        )

        # Calculate latency
        latency_ms = int((time.time() - start_time) * 1000)

        # Build response
        response = AIReplyResponse(
            decision=decision,
            risk_level=risk_level,
            intent=intent,
            topics=memory_result.get("topics") or [],
            messages=[AIMessage(**m) for m in messages] if decision == "RESPOND" else [],
            handoff=HandoffInfo(needed=should_handoff, reason=handoff_reason),
            memory_updates=MemoryUpdates(
                rolling_summary=memory_result.get("rolling_summary"),
                fan_memory_patch=memory_result.get("fan_memory_patch"),
                open_loops_patch=memory_result.get("open_loops_patch"),
            ),
            audit=AuditInfo(
                ai_run_id="",
                model=self.chat_service.model
            )
        )

        # Store AIRun for audit and idempotency
        ai_run = self._create_ai_run(
            payload=payload,
            decision=decision,
            risk_level=risk_level,
            intent=intent,
            raw_request=raw_request,
            latency_ms=latency_ms
        )
        self.db.add(ai_run)
        self.db.commit()
        self.db.refresh(ai_run)

        # Update response with the actual ai_run_id
        response.audit.ai_run_id = str(ai_run.id)

        # Update the stored response payload
        ai_run.response_payload = response.model_dump_json()
        self.db.commit()

        # Update memory if needed
        self._update_memory(payload, response)

        return response

    def _create_noop_response(
        self,
        payload: AIReplyRequest,
        raw_request: Optional[str],
        start_time: float
    ) -> AIReplyResponse:
        """Create a NOOP response when AI is disabled."""
        latency_ms = int((time.time() - start_time) * 1000)

        response = AIReplyResponse(
            decision="NOOP",
            risk_level="LOW",
            intent="other",
            topics=[],
            messages=[],
            handoff=HandoffInfo(needed=False, reason=""),
            memory_updates=MemoryUpdates(),
            audit=AuditInfo(ai_run_id="", model="none")
        )

        # Still log the request for audit
        ai_run = self._create_ai_run(
            payload=payload,
            decision="NOOP",
            risk_level="LOW",
            intent="other",
            raw_request=raw_request or payload.model_dump_json(),
            latency_ms=latency_ms,
            model_used="none"
        )
        self.db.add(ai_run)
        self.db.commit()
        self.db.refresh(ai_run)

        response.audit.ai_run_id = str(ai_run.id)
        ai_run.response_payload = response.model_dump_json()
        self.db.commit()

        return response

    def _create_ai_run(
        self,
        payload: AIReplyRequest,
        decision: str,
        risk_level: str,
        intent: str,
        raw_request: Optional[str],
        latency_ms: int,
        model_used: Optional[str] = None
    ) -> AIRun:
        """Create an AIRun record for audit logging."""
        return AIRun(
            request_id=payload.request_id,
            conversation_id=payload.conversation_id,
            creator_id=payload.creator_id,
            fan_id=payload.fan_id,
            decision=decision,
            risk_level=risk_level,
            intent=intent,
            request_payload=raw_request or payload.model_dump_json(),
            response_payload=None,
            model_used=model_used or self.chat_service.model,
            latency_ms=latency_ms
        )

    def _update_memory(self, payload: AIReplyRequest, response: AIReplyResponse):
        """Update memory based on response memory_updates."""
        if response.memory_updates.fan_memory_patch:
            self.memory_service.update_fan_memory(
                payload.creator_id,
                payload.fan_id,
                response.memory_updates.fan_memory_patch
            )

        if response.memory_updates.rolling_summary:
            self.memory_service.update_conversation_summary(
                payload.conversation_id,
                payload.creator_id,
                payload.fan_id,
                response.memory_updates.rolling_summary
            )

        if response.memory_updates.open_loops_patch:
            self.memory_service.update_open_loops(
                payload.creator_id,
                payload.fan_id,
                response.memory_updates.open_loops_patch
            )

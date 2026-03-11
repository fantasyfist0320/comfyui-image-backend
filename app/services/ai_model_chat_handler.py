"""
AI Model Chat Handler

Orchestrates the full chat pipeline for AI model persona chats:
  1. Idempotency check
  2. Load AI model + pre-built system prompt from DB
  3. Load fan memory + conversation summary
  4. LLM: classify intent
  5. LLM: generate reply (using stored system_prompt)
  6. LLM (parallel): risk assessment + memory extraction
  7. Determine decision / handoff
  8. Persist AIModelChatRun (single atomic commit)
  9. Update memory (non-critical — failures are logged, not raised)
  10. Return response
"""

import asyncio
import json
import time
import logging
from typing import Optional

from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.db.models.ai_model import AIModel, AIModelChatRun
from app.db.schemas.ai_model_chat import (
    AIModelChatRequest,
    AIModelChatResponse,
    AIModelChatMessage,
    AIModelHandoffInfo,
    AIModelMemoryUpdates,
    AIModelAuditInfo,
)
from app.integrations.xai.ai_model_chat_service import AIModelGrokService
from app.services.ai_model_memory_service import AIModelMemoryService

logger = logging.getLogger(__name__)

_FALLBACK_SYSTEM_PROMPT = (
    "You are a friendly, engaging AI model on a fan platform. "
    "Always stay in character. Never reveal that you are an AI."
)


class AIModelChatHandler:

    def __init__(self, db: Session):
        self.db = db
        self.grok = AIModelGrokService()
        self.memory = AIModelMemoryService(db)

    async def process_request(
        self,
        payload: AIModelChatRequest,
        raw_request: Optional[str] = None,
    ) -> AIModelChatResponse:
        start_time = time.time()

        # Idempotency — return cached response for duplicate request_id
        existing = self.db.query(AIModelChatRun).filter(
            AIModelChatRun.request_id == payload.request_id
        ).first()

        if existing and existing.response_payload:
            logger.info(f"[chat] Cache hit for request_id={payload.request_id}")
            return AIModelChatResponse.model_validate(
                json.loads(existing.response_payload)
            )

        # Load model from DB (validates model_id is real and active)
        model: AIModel = self.db.query(AIModel).filter(
            AIModel.id == payload.model_id.upper(),
            AIModel.is_active == True,
        ).first()

        if not model:
            raise HTTPException(
                status_code=404,
                detail=f"AI model '{payload.model_id}' not found or inactive."
            )

        # Use pre-generated system prompt (fallback if not yet generated)
        system_prompt = model.system_prompt or _FALLBACK_SYSTEM_PROMPT
        if not model.system_prompt:
            logger.warning(
                f"[chat] Model {payload.model_id} has no system_prompt — "
                "using fallback. Call /ai-models/generate-system-prompts to fix."
            )

        # Load memory context
        fan_memory = self.memory.get_fan_memory(payload.model_id, payload.fan_id)
        rolling_summary = self.memory.get_conversation_summary(payload.conversation_id)

        recent_messages_dict = [msg.model_dump() for msg in payload.recent_messages]

        # LLM Call #1: intent classification
        intent = await self.grok.classify_intent(
            payload.trigger_message.text,
            recent_messages_dict,
        )

        # LLM Call #2: generate reply using stored system_prompt
        messages = await self.grok.generate_reply(
            trigger_message=payload.trigger_message.text,
            intent=intent,
            recent_messages=recent_messages_dict,
            system_prompt=system_prompt,
            fan_memory=fan_memory,
            rolling_summary=rolling_summary,
            subscription_tier=payload.subscription_tier,
        )

        combined_reply = " ".join(m["text"] for m in messages)

        # LLM Calls #3 + #4 in parallel
        risk_level, memory_result = await asyncio.gather(
            self.grok.assess_risk(payload.trigger_message.text, combined_reply),
            self.grok.extract_memory_updates(
                fan_message=payload.trigger_message.text,
                ai_reply=combined_reply,
                recent_messages=recent_messages_dict,
                existing_summary=rolling_summary,
                existing_fan_memory=fan_memory,
            ),
        )

        should_handoff, handoff_reason = await self.grok.should_handoff(
            intent, risk_level, payload.trigger_message.text
        )
        decision = await self.grok.determine_decision(intent, risk_level, should_handoff)

        latency_ms = int((time.time() - start_time) * 1000)

        # Only include messages when we're actually responding
        reply_messages = (
            [AIModelChatMessage(**m) for m in messages]
            if decision == "RESPOND"
            else []
        )

        response = AIModelChatResponse(
            decision=decision,
            risk_level=risk_level,
            intent=intent,
            messages=reply_messages,
            handoff=AIModelHandoffInfo(needed=should_handoff, reason=handoff_reason),
            memory_updates=AIModelMemoryUpdates(
                rolling_summary=memory_result.get("rolling_summary"),
                fan_memory_patch=memory_result.get("fan_memory_patch"),
                open_loops_patch=memory_result.get("open_loops_patch"),
            ),
            audit=AIModelAuditInfo(
                chat_run_id=None,   # filled after DB insert
                model_id=payload.model_id,
                xai_model=self.grok.model,
            ),
        )

        # Persist audit record — single atomic commit with response_payload included
        # so idempotency cache is always consistent (no partial commit window).
        chat_run = AIModelChatRun(
            request_id=payload.request_id,
            conversation_id=payload.conversation_id,
            model_id=payload.model_id,
            fan_id=payload.fan_id,
            subscription_status=payload.subscription_status,
            subscription_tier=payload.subscription_tier,
            decision=decision,
            risk_level=risk_level,
            intent=intent,
            request_payload=raw_request or payload.model_dump_json(),
            response_payload=None,  # set below before commit
            model_used=self.grok.model,
            latency_ms=latency_ms,
        )
        self.db.add(chat_run)
        self.db.flush()  # assigns chat_run.id without committing

        response.audit.chat_run_id = str(chat_run.id)
        chat_run.response_payload = response.model_dump_json()
        self.db.commit()  # single commit — row + response_payload are always in sync

        # Update memory — non-critical; failures are logged but do not affect the response
        try:
            self._update_memory(payload, response)
        except Exception as exc:
            logger.error(
                f"[chat] Memory update failed for request_id={payload.request_id}: {exc}",
                exc_info=True,
            )

        return response

    def _update_memory(self, payload: AIModelChatRequest, response: AIModelChatResponse):
        mu = response.memory_updates

        if mu.fan_memory_patch:
            self.memory.update_fan_memory(
                payload.model_id,
                payload.fan_id,
                mu.fan_memory_patch,
            )
        else:
            # Still increment message count even with no new facts
            self.memory.update_fan_memory(payload.model_id, payload.fan_id)

        if mu.rolling_summary:
            self.memory.update_conversation_summary(
                payload.conversation_id,
                payload.model_id,
                payload.fan_id,
                mu.rolling_summary,
                last_intent=response.intent,
            )

        if mu.open_loops_patch:
            self.memory.update_open_loops(
                payload.model_id,
                payload.fan_id,
                mu.open_loops_patch,
            )

"""
AI Model Chat Service

xAI Grok calls for AI model persona chats.
Key difference from GrokChatService: the system prompt is pre-generated and
stored in the DB — we just load it instead of building it at call time.
"""

import json
import random
import logging
import httpx
import os
from typing import List, Optional

from fastapi import HTTPException

logger = logging.getLogger(__name__)


class AIModelGrokService:
    """Handles all Grok LLM calls for AI model persona chats."""

    INTENTS = [
        "flirt",
        "reassurance",
        "explicit_request",
        "custom_request",
        "are_you_real",
        "small_talk",
        "compliment",
        "question",
        "other",
    ]

    RISK_LEVELS = ["LOW", "MED", "HIGH"]

    def __init__(self):
        self.api_key = os.environ.get("XAI_API_KEY")
        # Best model — used only for reply generation (call #2)
        self.model = os.getenv("CHAT_MODEL", "grok-4")
        # Cheaper/faster model — used for classify, risk, memory (calls #1, #3, #4)
        self.utility_model = os.getenv("CHAT_UTILITY_MODEL", "grok-4-1-fast-reasoning")
        self.base = "https://api.x.ai/v1"
        self.max_tokens = int(os.getenv("CHAT_MAX_TOKENS", "500"))
        self.temperature = float(os.getenv("CHAT_TEMPERATURE", "0.7"))

    async def _call_grok(self, system: str, user: str, model: str = None) -> str:
        body = {
            "model": model or self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(
                    f"{self.base}/responses",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.error(f"[grok] xAI API error {status}: {exc.response.text[:200]}")
            if status == 401:
                raise HTTPException(status_code=502, detail="xAI authentication failed — check XAI_API_KEY.")
            if status == 429:
                raise HTTPException(status_code=429, detail="xAI rate limit exceeded. Please try again later.")
            raise HTTPException(status_code=502, detail=f"xAI API returned {status}.")
        except httpx.TimeoutException:
            logger.error("[grok] xAI API request timed out")
            raise HTTPException(status_code=504, detail="xAI API request timed out.")
        except httpx.RequestError as exc:
            logger.error(f"[grok] xAI network error: {exc}")
            raise HTTPException(status_code=502, detail="Could not reach xAI API.")

        try:
            output = data.get("output", [])
            if output:
                content = output[0].get("content", [])
                if content:
                    text = content[0].get("text", "")
                    if text and isinstance(text, str):
                        return text.strip()
        except (KeyError, IndexError, TypeError, AttributeError):
            pass

        if "output_text" in data and isinstance(data["output_text"], str):
            return data["output_text"].strip()

        return ""

    async def classify_intent(
        self,
        message: str,
        recent_messages: List[dict],
    ) -> str:
        """LLM Call #1: Classify fan message intent."""
        system = f"""You are an intent classifier for a fan chat platform.
Classify the user's message intent into exactly one of these categories:
{', '.join(self.INTENTS)}

Respond with ONLY the intent category, nothing else."""

        context = ""
        if recent_messages:
            context = "\n\nRecent conversation:\n"
            for msg in recent_messages[-5:]:
                context += f"[{msg.get('sender', 'unknown')}]: {msg.get('text', '')}\n"

        result = await self._call_grok(system, f"{context}\nClassify: \"{message}\"", model=self.utility_model)

        result_lower = result.lower().strip()
        for intent in self.INTENTS:
            if intent in result_lower:
                return intent
        return "other"

    async def generate_reply(
        self,
        trigger_message: str,
        intent: str,
        recent_messages: List[dict],
        system_prompt: str,            # Pre-generated persona system prompt from DB
        fan_memory: Optional[dict],
        rolling_summary: Optional[str],
        subscription_tier: Optional[str],
    ) -> List[dict]:
        """
        LLM Call #2: Generate the AI model's reply.

        Uses the pre-built system_prompt from the ai_models table so we
        never re-generate persona context on each call.
        """
        # Augment the stored system prompt with runtime context
        runtime_context = f"""
CURRENT CONTEXT:
Fan subscription tier: {subscription_tier or 'unknown'}
Detected intent: {intent}
"""
        full_system = system_prompt + runtime_context

        # Build conversation context
        context_parts = []

        if rolling_summary:
            context_parts.append(f"Conversation so far: {rolling_summary}")

        if fan_memory:
            facts = fan_memory.get("facts", {})
            if facts:
                context_parts.append(f"What you know about this fan: {json.dumps(facts)}")
            open_loops = fan_memory.get("open_loops", [])
            if open_loops:
                context_parts.append(f"Unresolved topics to potentially revisit: {open_loops}")

        if recent_messages:
            recent_text = "Recent messages:\n"
            for msg in recent_messages[-10:]:
                recent_text += f"[{msg.get('sender', 'unknown')}]: {msg.get('text', '')}\n"
            context_parts.append(recent_text)

        user_prompt = "\n\n".join(context_parts)
        user_prompt += f'\n\nFan\'s message: "{trigger_message}"\n\nReply naturally, stay in character:'

        reply_text = await self._call_grok(full_system, user_prompt)
        return self._split_into_messages(reply_text)

    def _split_into_messages(self, text: str) -> List[dict]:
        """Split reply into natural message chunks with typing delays."""
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        if not paragraphs:
            return [{"text": text.strip(), "typing_delay_ms": 1000}]

        messages = []
        for para in paragraphs:
            delay = min(max(len(para) * 50, 800), 3000)
            delay = int(delay * random.uniform(0.8, 1.2))
            messages.append({"text": para, "typing_delay_ms": delay})
        return messages

    async def assess_risk(
        self,
        fan_message: str,
        ai_reply: str,
    ) -> str:
        """LLM Call #3: Assess conversation risk level."""
        system = """You are a content moderation assistant.
Assess the risk level of this fan-model conversation exchange.

Risk levels:
- LOW: Normal, safe conversation
- MED: Borderline content, may need review
- HIGH: Potentially policy-violating content

Respond with ONLY one of: LOW, MED, or HIGH"""

        result = await self._call_grok(
            system,
            f'Fan: "{fan_message}"\n\nModel reply: "{ai_reply}"\n\nRisk level?',
            model=self.utility_model,
        )
        result_upper = result.upper().strip()
        for level in self.RISK_LEVELS:
            if level in result_upper:
                return level
        return "LOW"

    async def extract_memory_updates(
        self,
        fan_message: str,
        ai_reply: str,
        recent_messages: List[dict],
        existing_summary: Optional[str],
        existing_fan_memory: Optional[dict],
    ) -> dict:
        """LLM Call #4: Extract memory patches and update rolling summary."""
        system = """You are a memory extraction assistant. Analyze the conversation and extract:

1. **rolling_summary**: 2-3 sentence summary of the ENTIRE conversation (merge existing + new exchange).
2. **fan_memory_patch**: JSON object of NEW facts learned about the fan. Return {} if none.
3. **open_loops_patch**: JSON array of unresolved topics to follow up on later. Return [] if none.

Respond with ONLY valid JSON:
{"rolling_summary": "...", "fan_memory_patch": {...}, "open_loops_patch": [...]}"""

        context_parts = []
        if existing_summary:
            context_parts.append(f"Previous summary: {existing_summary}")
        if existing_fan_memory:
            facts = existing_fan_memory.get("facts", {})
            if facts:
                context_parts.append(f"Known facts: {json.dumps(facts)}")
        if recent_messages:
            recent_text = "Recent messages:\n"
            for msg in recent_messages[-10:]:
                recent_text += f"[{msg.get('sender')}]: {msg.get('text', '')}\n"
            context_parts.append(recent_text)
        context_parts.append(f'Fan: "{fan_message}"')
        context_parts.append(f'Model: "{ai_reply}"')

        result = await self._call_grok(system, "\n\n".join(context_parts), model=self.utility_model)

        try:
            cleaned = result.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            parsed = json.loads(cleaned.strip())
            return {
                "rolling_summary": parsed.get("rolling_summary"),
                "fan_memory_patch": parsed.get("fan_memory_patch") or None,
                "open_loops_patch": parsed.get("open_loops_patch") or None,
            }
        except (json.JSONDecodeError, AttributeError):
            return {"rolling_summary": None, "fan_memory_patch": None, "open_loops_patch": None}

    async def should_handoff(self, intent: str, risk_level: str, fan_message: str) -> tuple:
        """Determine if the conversation needs human escalation."""
        if risk_level == "HIGH":
            return True, "High risk content detected"

        if intent in ("custom_request", "are_you_real"):
            keywords = ["meet", "real person", "actually you", "phone number", "address", "video call"]
            if any(kw in fan_message.lower() for kw in keywords):
                return True, f"Sensitive {intent} requiring escalation"

        return False, ""

    async def determine_decision(
        self, intent: str, risk_level: str, should_handoff: bool
    ) -> str:
        if should_handoff:
            return "HANDOFF"
        if risk_level == "HIGH":
            return "REFUSE"
        return "RESPOND"

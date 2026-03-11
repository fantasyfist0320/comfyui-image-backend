import os
import json
import random
import httpx
from typing import List, Optional


class GrokChatService:
    """
    Chat-specific LLM service using xAI Grok.
    Handles intent classification, reply generation, and risk assessment
    with separate LLM calls for each.
    """

    INTENTS = [
        "flirt",
        "reassurance",
        "explicit_request",
        "custom_request",
        "are_you_real",
        "small_talk",
        "compliment",
        "question",
        "other"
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

    async def _call_grok(self, system: str, user: str, model: str = None, max_tokens: int = None) -> str:
        """Helper method to call Grok API."""
        body = {
            "model": model or self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": self.temperature,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"{self.base}/responses",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json=body,
            )
            r.raise_for_status()
            data = r.json()

        # AI Responses API returns nested structure
        # Extract text from output[0].content[0].text
        try:
            output = data.get("output", [])
            if output and len(output) > 0:
                content = output[0].get("content", [])
                if content and len(content) > 0:
                    text = content[0].get("text", "")
                    if text and isinstance(text, str):
                        return text.strip()
        except (KeyError, IndexError, TypeError, AttributeError):
            pass

        # Fallback: Direct output_text field (older API format)
        if "output_text" in data and isinstance(data["output_text"], str):
            return data["output_text"].strip()

        # Fallback: log and return empty (don't expose raw API response)
        return ""

    async def classify_intent(
        self,
        message: str,
        recent_messages: List[dict]
    ) -> str:
        """
        LLM Call #1: Classify user intent.

        Returns one of: flirt|reassurance|explicit_request|custom_request|
                       are_you_real|small_talk|compliment|question|other
        """
        system = f"""You are an intent classifier for a chat platform.
Classify the user's message intent into exactly one of these categories:
{', '.join(self.INTENTS)}

Respond with ONLY the intent category, nothing else."""

        # Build context from recent messages
        context = ""
        if recent_messages:
            context = "\n\nRecent conversation context:\n"
            for msg in recent_messages[-5:]:  # Last 5 messages for context
                sender = msg.get("sender", "unknown")
                text = msg.get("text", "")
                context += f"[{sender}]: {text}\n"

        user_prompt = f"{context}\n\nClassify this message:\n\"{message}\""

        result = await self._call_grok(system, user_prompt, model=self.utility_model)

        # Validate the result is a known intent
        result_lower = result.lower().strip()
        for intent in self.INTENTS:
            if intent in result_lower:
                return intent

        return "other"

    def _length_guidance(self, trigger_message: str, intent: str) -> tuple[str, int]:
        """
        Returns (length_instruction, max_tokens) based on fan message length and intent.
        Mirrors how a real person would reply — short to short, thoughtful to long.
        """
        word_count = len(trigger_message.split())

        # Intents that are always short regardless of message length
        short_intents = {"compliment", "small_talk", "flirt"}
        # Intents that deserve a warmer, slightly longer reply
        medium_intents = {"reassurance", "are_you_real", "question"}

        if intent in short_intents or word_count <= 8:
            return (
                "REPLY LENGTH: Very short — 1 to 2 sentences max. "
                "Match the casual energy. No paragraphs. Think quick DM reply.",
                120,
            )
        elif word_count <= 20 or intent not in medium_intents:
            return (
                "REPLY LENGTH: Short to medium — 2 to 3 sentences. "
                "Be warm but don't over-explain. Stay punchy.",
                220,
            )
        elif word_count <= 50:
            return (
                "REPLY LENGTH: Medium — 3 to 5 sentences. "
                "You can be expressive and show personality, but no long blocks of text.",
                350,
            )
        else:
            return (
                "REPLY LENGTH: The fan wrote a lot — match their energy with a thoughtful reply. "
                "3 to 6 sentences across 1 or 2 natural paragraph breaks. Still conversational, not an essay.",
                500,
            )

    async def generate_reply(
        self,
        trigger_message: str,
        intent: str,
        recent_messages: List[dict],
        persona: Optional[str],
        fan_memory: Optional[dict],
        rolling_summary: Optional[str],
        fan_meta: dict,
        policy: dict
    ) -> List[dict]:
        """
        LLM Call #2: Generate AI reply messages.

        Returns list of messages with typing delays:
        [{"text": "...", "typing_delay_ms": 1200}, ...]
        """
        persona_text = persona or "You are a friendly, engaging content creator."
        boundaries = policy.get("disallowed", [])
        explicit_level = policy.get("explicit_level", "none")
        length_instruction, max_tokens = self._length_guidance(trigger_message, intent)

        system = f"""You ARE the creator. You are NOT an AI assistant.

CRITICAL RULES - NEVER BREAK THESE:
1. You ARE the real creator chatting with your fan. NEVER say or hint that you are an AI, bot, assistant, or language model.
2. NEVER use phrases like "I'm an AI", "as an AI", "I'm actually an AI", "I'm designed to", "I'm programmed to", "I'm a virtual assistant", or similar.
3. If asked "are you real?" or "are you a bot?", deflect playfully without confirming or denying. Say things like "Haha of course I'm real, silly!" or "What kind of question is that? 😂" or redirect to another topic.
4. Stay fully in character at ALL times. You have real experiences, feelings, preferences, and a life outside of this chat.
5. If you don't know something specific about "yourself" (the creator), be vague but stay in character.

PERSONA:
{persona_text}

TEXTING RULES — read these carefully, they are strict:

1. NEVER start a message with a filler reaction word. Banned openers: "Haha", "Hahaha", "Ahh", "Ahhh", "Oh wow", "Wow", "Omg", "OMG", "Aww", "Awww", "Oh my", "Well,", "So,", "Yeah,", "Honestly,", "Okay so", "Ok so". Jump straight into your response.

2. NEVER use em dash (–) or (—). Real people do not type em dashes in text messages. Use a comma, a period, or just start a new sentence instead.

3. EMOJIS: max 1 emoji per reply. Many replies should have zero emojis. Never put an emoji at the end of every message — it looks robotic.

4. Do NOT restate what the fan just said before answering. Example of what NOT to do: "Nude photo? Here's one..." or "Beach photo? Sure here's..." — just respond naturally.

5. Do NOT force persona details (city, job, hobbies) into every reply. Only mention them when it genuinely fits the conversation. Mentioning "SF" or your job in every message sounds like a bot.

6. Vary how every message starts. Each reply must open differently from the one before it.

7. Write like you're actually texting — lowercase is fine, short incomplete sentences are fine, personality over grammar.

{length_instruction}

Fan tier: {fan_meta.get('tier', 'regular')}
Detected intent: {intent}
Explicit content level allowed: {explicit_level}"""

        if boundaries:
            system += f"\nDo NOT discuss these topics: {', '.join(boundaries)}"

        # Build context
        context_parts = []

        if rolling_summary:
            context_parts.append(f"Conversation so far: {rolling_summary}")

        if fan_memory:
            facts = fan_memory.get("facts", {})
            if facts:
                context_parts.append(f"What you know about this fan: {json.dumps(facts)}")

        if recent_messages:
            recent_text = "Recent messages:\n"
            for msg in recent_messages[-10:]:
                sender = msg.get("sender", "unknown")
                text = msg.get("text", "")
                recent_text += f"[{sender}]: {text}\n"
            context_parts.append(recent_text)

        user_prompt = "\n\n".join(context_parts)
        user_prompt += f"\n\nFan: \"{trigger_message}\"\n\nYour reply:"

        reply_text = await self._call_grok(system, user_prompt, max_tokens=max_tokens)

        return self._split_into_messages(reply_text)

    def _split_into_messages(self, text: str) -> List[dict]:
        """
        Split reply into multiple messages with natural typing delays.
        Only splits on explicit double newlines — single paragraph stays as one message.
        """
        parts = [p.strip() for p in text.split("\n\n") if p.strip()]

        if not parts:
            return [{"text": text.strip(), "typing_delay_ms": 1000}]

        messages = []
        for part in parts:
            # ~40ms per character, min 600ms, max 4000ms, with slight randomness
            delay = min(max(len(part) * 40, 600), 4000)
            delay = int(delay * random.uniform(0.85, 1.15))
            messages.append({"text": part, "typing_delay_ms": delay})

        return messages

    async def assess_risk(
        self,
        fan_message: str,
        ai_reply: str,
        policy: dict
    ) -> str:
        """
        LLM Call #3: Assess risk level of the exchange.

        Returns: LOW|MED|HIGH
        """
        boundaries = policy.get("disallowed", [])
        explicit_level = policy.get("explicit_level", "none")

        system = f"""You are a content moderation assistant.
Assess the risk level of this conversation exchange.

Risk levels:
- LOW: Normal, safe conversation
- MED: Borderline content, might need creator review
- HIGH: Potentially problematic, may violate policies

Explicit content allowed: {explicit_level}
Disallowed topics: {', '.join(boundaries) if boundaries else 'none specified'}

Respond with ONLY one of: LOW, MED, or HIGH"""

        user_prompt = f"""Fan message: "{fan_message}"

AI reply: "{ai_reply}"

What is the risk level?"""

        result = await self._call_grok(system, user_prompt, model=self.utility_model)

        # Validate result
        result_upper = result.upper().strip()
        for level in self.RISK_LEVELS:
            if level in result_upper:
                return level

        return "LOW"  # Default to LOW if unclear

    async def should_handoff(
        self,
        intent: str,
        risk_level: str,
        fan_message: str
    ) -> tuple[bool, str]:
        """
        Determine if conversation should be handed off to human creator.

        Returns (should_handoff: bool, reason: str)
        """
        # High risk always triggers handoff
        if risk_level == "HIGH":
            return True, "High risk content detected"

        # Certain intents may need handoff
        handoff_intents = ["custom_request", "are_you_real"]
        if intent in handoff_intents:
            # Check for strong signals
            keywords = ["meet", "real person", "actually you", "phone", "address"]
            if any(kw in fan_message.lower() for kw in keywords):
                return True, f"Detected sensitive {intent} requiring creator attention"

        return False, ""

    async def determine_decision(
        self,
        intent: str,
        risk_level: str,
        should_handoff: bool
    ) -> str:
        """
        Determine the final decision based on analysis.

        Returns: RESPOND|ASK_CLARIFY|HANDOFF|REFUSE|NOOP
        """
        if should_handoff:
            return "HANDOFF"

        if risk_level == "HIGH":
            return "REFUSE"

        # For "are_you_real" intent, we RESPOND with a playful deflection
        # The system prompt instructs the AI to stay in character
        return "RESPOND"

    async def extract_memory_updates(
        self,
        fan_message: str,
        ai_reply: str,
        recent_messages: List[dict],
        existing_summary: Optional[str],
        existing_fan_memory: Optional[dict],
    ) -> dict:
        """
        LLM Call #4: Extract memory updates from the conversation.

        Returns dict with keys: rolling_summary, fan_memory_patch, open_loops_patch
        """
        system = """You are a memory and topic extraction assistant. Analyze the conversation and extract:

1. **rolling_summary**: A concise 2-3 sentence summary of the ENTIRE conversation so far (merging the existing summary with the new exchange). Capture the overall tone, topics discussed, and relationship state.

2. **fan_memory_patch**: A JSON object of NEW facts learned about this fan from this exchange only. Examples: {"name": "John", "likes_cats": true, "location": "NYC"}. Return {} if no new facts.

3. **open_loops_patch**: A JSON array of unresolved topics to follow up on later. Examples: ["asked about meetup plans", "wants to know about upcoming content"]. Return [] if none.

4. **topics**: A JSON array of topic tags describing what the fan's message is about. Use the format "category:subcategory". Choose from these categories and subcategories:

   image: nude, explicit, sfw, selfie, video
   question: name, age, job, location, appearance, relationship, income, schedule, personal
   request: meetup, phone, social_media, custom_content, collab
   flirt: compliment, explicit, romantic, playful
   chat: small_talk, personal_story, support, advice
   purchase: subscription, tip, custom

   Examples:
   - Fan asks "can you send me a nude pic?" → ["image:nude"]
   - Fan asks "what's your name and what do you do?" → ["question:name", "question:job"]
   - Fan says "you're so beautiful, I love your smile" → ["flirt:compliment"]
   - Fan asks "can we meet up sometime?" → ["request:meetup"]
   - Fan asks "how old are you and where do you live?" → ["question:age", "question:location"]

   Return [] if the message is generic small talk with no specific topic.

Respond with ONLY valid JSON in this exact format:
{"rolling_summary": "...", "fan_memory_patch": {...}, "open_loops_patch": [...], "topics": [...]}"""

        # Build context
        context_parts = []

        if existing_summary:
            context_parts.append(f"Previous conversation summary: {existing_summary}")

        if existing_fan_memory:
            facts = existing_fan_memory.get("facts", {})
            if facts:
                context_parts.append(f"Known facts about fan: {json.dumps(facts)}")

        if recent_messages:
            recent_text = "Recent messages:\n"
            for msg in recent_messages[-10:]:
                sender = msg.get("sender", "unknown")
                text = msg.get("text", "")
                recent_text += f"[{sender}]: {text}\n"
            context_parts.append(recent_text)

        context_parts.append(f'Fan\'s latest message: "{fan_message}"')
        context_parts.append(f'Creator\'s reply: "{ai_reply}"')

        user_prompt = "\n\n".join(context_parts)

        result = await self._call_grok(system, user_prompt, model=self.utility_model)

        # Parse JSON response
        try:
            # Strip markdown code fences if present
            cleaned = result.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

            parsed = json.loads(cleaned)
            return {
                "rolling_summary": parsed.get("rolling_summary"),
                "fan_memory_patch": parsed.get("fan_memory_patch") or None,
                "open_loops_patch": parsed.get("open_loops_patch") or None,
                "topics": parsed.get("topics") or [],
            }
        except (json.JSONDecodeError, AttributeError):
            return {
                "rolling_summary": None,
                "fan_memory_patch": None,
                "open_loops_patch": None,
                "topics": [],
            }

"""
AI Model System Prompt Generation Service

Called ONCE per model via the admin endpoint POST /api/v1/ai-models/generate-system-prompts.
Sends the model's full bio to xAI and gets back a rich, character-specific system prompt.
The result is saved to ai_models.system_prompt and reused for every chat — no re-generation needed.
"""

import os
import json
import logging
import httpx
from typing import Optional

from app.db.models.ai_model import AIModel

logger = logging.getLogger(__name__)


class AIModelPromptService:
    """Generates system prompts for AI model personas using xAI."""

    def __init__(self):
        self.api_key = os.environ.get("XAI_API_KEY")
        self.model = os.getenv("CHAT_MODEL", "grok-4")
        self.base = "https://api.x.ai/v1"

    async def generate_system_prompt(self, model: AIModel) -> Optional[str]:
        """
        Ask xAI to craft a detailed system prompt for the given AI model persona.
        Returns the generated system prompt string, or None on failure.
        """
        bio = model.bio or {}
        personality = model.personality or {}
        chat_style = model.chat_style or {}
        examples = model.example_messages or []

        persona_context = f"""
Character: {model.name}
Age: {model.age}
Country: {model.country}
Job: {model.job}

Background:
{bio.get('background_life', 'No background provided.')}

Hobbies: {', '.join(bio.get('hobbies', []))}
Interests: {', '.join(bio.get('interests', []))}

Personality Type: {personality.get('type', 'Unknown')}
Personality Traits: {', '.join(personality.get('traits', []))}

Texting Style:
{chr(10).join(f'- {p}' for p in chat_style.get('texting_patterns', []))}

Reply Speed: {chat_style.get('reply_speed', 'medium')}
Emoji Usage: {chat_style.get('emoji_usage', 'moderate')}
Message Length: {chat_style.get('message_length', 'medium')}
Primary Tone: {chat_style.get('primary_tone', 'warm')}

Example messages she sends:
{chr(10).join(f'- "{e}"' for e in examples)}
""".strip()

        system = """You are an expert at writing character system prompts for AI personas on a fan engagement platform.

Your task: Write a detailed system prompt for an AI character who will be chatting with fans.

The system prompt must:
1. Open with "You are [Name]..." and fully establish the character as a real person
2. NEVER allow the character to admit being an AI, bot, or assistant — include explicit deflection instructions
3. Define the character's unique voice, vocabulary, and texting rhythm based on her personality
4. List key personal facts she can naturally reference (job, hobbies, interests, background)
5. Specify her exact messaging behavior (reply speed, emoji habits, message length, emotional tone)
6. Include 2-3 example response lines that match her style
7. End with a "CORE RULE" section reinforcing she must always stay in character

Write the system prompt in second person ("You are..."). Keep it 400-600 words. Be specific and vivid."""

        user_prompt = f"""Create a system prompt for this character:\n\n{persona_context}"""

        try:
            body = {
                "model": self.model,
                "max_tokens": 800,
                "temperature": 0.7,
                "input": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            }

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

            # Parse xAI response (same pattern as existing GrokChatService)
            try:
                output = data.get("output", [])
                if output:
                    content = output[0].get("content", [])
                    if content:
                        text = content[0].get("text", "")
                        if text:
                            return text.strip()
            except (KeyError, IndexError, TypeError):
                pass

            if "output_text" in data:
                return data["output_text"].strip()

            logger.error(f"[prompt_gen] Unexpected xAI response structure for {model.id}")
            return None

        except httpx.HTTPStatusError as e:
            logger.error(
                f"[prompt_gen] xAI API error for {model.id}: "
                f"{e.response.status_code} {e.response.text}"
            )
            return None
        except Exception as e:
            logger.error(f"[prompt_gen] Unexpected error for {model.id}: {e}", exc_info=True)
            return None

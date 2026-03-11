"""Image prompt service for SFW/NSFW judgment and prompt enrichment."""

import os
import json
import logging
from typing import Optional
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)


@dataclass
class PromptAnalysisResult:
    """Result of prompt analysis including content type and enriched prompt."""
    content_type: str  # "sfw" or "nsfw"
    enriched_prompt: str


class ImagePromptService:
    """
    Analyzes user prompts to determine content type and enrich them.

    Single xAI call that:
    1. Judges if the prompt is SFW or NSFW
    2. Enriches the prompt with detailed descriptions for image generation
    """

    def __init__(self):
        self.api_key = os.environ.get("XAI_API_KEY")
        self.model = os.getenv("XAI_MODEL", "grok-4")
        self.base = "https://api.x.ai/v1"

    async def analyze_and_enrich_prompt(
        self,
        user_prompt: str,
        character_bio: Optional[str] = None
    ) -> PromptAnalysisResult:
        """
        Analyze user prompt for content type and enrich it for image generation.

        Args:
            user_prompt: The user's text prompt
            character_bio: Optional character bio for context

        Returns:
            PromptAnalysisResult with content_type and enriched_prompt
        """
        logger.info(f"Analyzing prompt: {user_prompt[:50]}...")

        system = """You are an expert prompt engineer for AI image generation models that use a reference image of a real person.

Your task is to:
1. Classify whether the request is SFW (safe for work) or NSFW (not safe for work)
2. Enrich the prompt with precise scene, posture, expression, and atmosphere details

Content Classification:
- SFW: Portraits, lifestyle, fashion, casual, artistic non-explicit content
- NSFW: Explicit, sexually suggestive, adult, or intimate content

CRITICAL RULE — NEVER add physical appearance descriptions:
- Do NOT add or modify: hair color, hair style, skin tone, body type, body shape, eye color, facial features, or any physical attribute of the person.
- The person's appearance comes entirely from the reference image. Any physical descriptors in the prompt will destroy character consistency.

WHAT TO ENRICH instead — expand and add detail to:
- Scene and environment (specific location, setting details, time of day)
- Posture and body pose (precise body language, arm position, stance, head angle)
- Facial expression and emotional mood (exact emotion conveyed)
- Outfit / clothing (specific garment details if mentioned by the user)
- Lighting (quality, direction, color temperature)
- Background atmosphere (depth, bokeh, environmental details)
- Camera framing (portrait, mid-shot, wide)

PROMPT FORMAT:
- Natural descriptive language — no keyword lists or comma-separated tags
- 40-70 words
- End with: photorealistic, sharp focus, professional photography

Return ONLY a valid JSON object — no markdown, no extra text:
{
  "content_type": "sfw" or "nsfw",
  "enriched_prompt": "enriched prompt here"
}"""

        context = ""
        if character_bio:
            context = f"\n\nCharacter context (for scene inspiration only — do not use for physical description): {character_bio}"

        user_message = f"""Classify and enrich this image generation request. Remember: enrich the scene, pose, expression, and atmosphere only — do NOT add any physical appearance descriptions.{context}

User's request: "{user_prompt}"

Return the JSON response:"""

        body = {
            "model": self.model,
            "max_tokens": 500,
            "temperature": 0.7,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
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

        # Extract response text
        response_text = self._extract_response(data)
        logger.debug(f"Raw analysis response: {response_text[:200]}...")

        # Parse JSON response
        result = self._parse_response(response_text, user_prompt)

        logger.info(f"Analysis result: content_type={result.content_type}")
        return result

    def _extract_response(self, data: dict) -> str:
        """Extract text response from xAI API response."""
        # Path 1: Direct output_text field
        if "output_text" in data:
            return data["output_text"].strip()

        # Path 2: Nested in output[0].content[0].text
        try:
            output = data.get("output", [])
            if output and len(output) > 0:
                content = output[0].get("content", [])
                if content and len(content) > 0:
                    text = content[0].get("text", "")
                    if text:
                        return text.strip()
        except (KeyError, IndexError, TypeError):
            pass

        # Path 3: Check for 'text' field directly
        if "text" in data:
            return data["text"].strip()

        logger.warning(f"Could not extract response from: {data}")
        return ""

    def _parse_response(self, response_text: str, fallback_prompt: str) -> PromptAnalysisResult:
        """Parse JSON response from xAI."""
        text = response_text.strip()

        # Remove markdown code blocks if present
        if text.startswith("```"):
            lines = text.split("\n")
            json_lines = []
            in_code_block = False
            for line in lines:
                if line.startswith("```"):
                    in_code_block = not in_code_block
                    continue
                if in_code_block:
                    json_lines.append(line)
            text = "\n".join(json_lines)

        # Try to parse as JSON
        try:
            result = json.loads(text)
            content_type = result.get("content_type", "sfw").lower()
            enriched_prompt = result.get("enriched_prompt", fallback_prompt)

            # Validate content_type
            if content_type not in ["sfw", "nsfw"]:
                content_type = "sfw"

            return PromptAnalysisResult(
                content_type=content_type,
                enriched_prompt=enriched_prompt
            )
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse JSON response, using fallback")
            # Fallback: try to detect content type from text
            content_type = "nsfw" if any(
                word in text.lower()
                for word in ["nsfw", "explicit", "adult", "sexual"]
            ) else "sfw"

            return PromptAnalysisResult(
                content_type=content_type,
                enriched_prompt=fallback_prompt
            )

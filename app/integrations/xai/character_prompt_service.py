"""Character prompt generation service using xAI Grok."""

import os
import json
import logging
from typing import List

import httpx

logger = logging.getLogger(__name__)


class CharacterPromptService:
    """
    Generates varied image generation prompts for character portraits.
    Uses xAI Grok to create 5 unique prompts based on character bio.
    """

    def __init__(self):
        self.api_key = os.environ.get("XAI_API_KEY")
        self.model = os.getenv("XAI_MODEL", "grok-4")
        self.base = "https://api.x.ai/v1"

    async def generate_character_prompts(
        self,
        bio: str,
        num_prompts: int = 5
    ) -> List[str]:
        """
        Generate multiple unique image prompts based on character bio.

        Args:
            bio: Character biography/description
            num_prompts: Number of prompts to generate (default 5)

        Returns:
            List of prompt strings for image generation
        """
        logger.info(f"Generating {num_prompts} character prompts from bio")

        system = """You are an expert prompt engineer for AI image generation models that use a reference image of a person.

CRITICAL RULE — NEVER describe physical appearance:
- Do NOT mention: hair color, hair style, hair length, skin tone, skin color, body type, body shape, weight, height, eye color, facial features, ethnicity, or any physical attribute of the person.
- The reference image already contains the person's appearance. Adding physical descriptors will break character consistency.

WHAT TO FOCUS ON instead:
- Scene / location / environment (e.g. rooftop terrace, cozy café, sunlit bedroom, city street at dusk)
- Posture and body pose (e.g. leaning against a wall, sitting cross-legged, reaching forward, arms relaxed at sides)
- Facial expression and emotional mood (e.g. soft confident smile, playful laugh, serious and thoughtful gaze)
- Outfit and clothing style (e.g. flowy summer dress, tailored blazer, casual oversized hoodie)
- Lighting atmosphere (e.g. warm golden hour, soft studio light, dramatic side lighting, neon glow)
- Camera framing (e.g. close-up portrait, mid-shot, wide environmental shot)
- Background atmosphere and details (e.g. blurred bokeh city lights, rustic brick wall, tropical beach at sunset)

PROMPT FORMAT:
- Natural descriptive language — no keyword lists, no comma-separated tags
- 40-70 words per prompt
- End each prompt with: photorealistic, sharp focus, professional photography

Generate {num_prompts} prompts that are SIGNIFICANTLY different from each other in scene, mood, and posture.

Return ONLY a JSON array of strings. No markdown, no explanation.
Example: ["prompt 1 here", "prompt 2 here", "prompt 3 here"]"""

        user_prompt = f"""Based on this character's personality and lifestyle, generate {num_prompts} unique image generation prompts that reflect who they are through scene, posture, and atmosphere — without describing their physical appearance.

Character Bio:
{bio}

Generate {num_prompts} varied prompts as a JSON array:"""

        body = {
            "model": self.model,
            "max_tokens": 2000,
            "temperature": 0.8,  # Higher temperature for more variety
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
                    "Content-Type": "application/json"
                },
                json=body,
            )
            r.raise_for_status()
            data = r.json()

        # Extract response text
        response_text = self._extract_response(data)
        logger.debug(f"Raw prompt response: {response_text[:200]}...")

        # Parse JSON array of prompts
        prompts = self._parse_prompts(response_text, num_prompts)

        logger.info(f"Generated {len(prompts)} prompts successfully")
        return prompts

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

    def _parse_prompts(self, response_text: str, expected_count: int) -> List[str]:
        """Parse JSON array of prompts from response text."""
        # Try to find JSON array in response
        text = response_text.strip()

        # Remove markdown code blocks if present
        if text.startswith("```"):
            lines = text.split("\n")
            # Find the JSON content between ``` markers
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
            prompts = json.loads(text)
            if isinstance(prompts, list) and len(prompts) > 0:
                return [str(p) for p in prompts[:expected_count]]
        except json.JSONDecodeError:
            logger.warning("Failed to parse prompts as JSON, trying fallback")

        # Fallback: try to extract prompts from text
        # Look for numbered list or quoted strings
        import re

        # Try to find quoted strings
        quoted = re.findall(r'"([^"]+)"', text)
        if len(quoted) >= expected_count:
            return quoted[:expected_count]

        # Try numbered list
        numbered = re.findall(r'\d+[.):]\s*(.+)', text)
        if len(numbered) >= expected_count:
            return numbered[:expected_count]

        # Last resort: split by newlines
        lines = [l.strip() for l in text.split('\n') if l.strip() and len(l.strip()) > 20]
        if len(lines) >= expected_count:
            return lines[:expected_count]

        logger.error(f"Could not parse {expected_count} prompts from response")
        raise ValueError(f"Failed to generate {expected_count} prompts from AI response")

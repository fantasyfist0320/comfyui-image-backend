import os
import httpx

class GrokPromptService:
    def __init__(self) -> None:
        self.api_key = os.environ["XAI_API_KEY"]
        self.model = os.getenv("XAI_MODEL", "grok-4")
        self.base = "https://api.x.ai/v1"

    async def rewrite_prompt(self, user_prompt: str, style: str = "photorealistic") -> str:
        system = (
            "You are a prompt engineer for photorealistic image generation. "
            "Return ONLY the final prompt text, no quotes, no markdown."
        )
        user = (
            f"Rewrite and expand this prompt for {style} high-quality image generation. "
            f"Need to be decribe the character's posture, facial expression, clothes and background settings with qwen style.: {user_prompt}"
        )
        body = {
            "model": self.model,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"{self.base}/responses",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=body,
            )
            r.raise_for_status()
            data = r.json()

        # xAI Responses API returns structured output; handle common patterns:
        try:
            # Many "responses" APIs have `output_text` or nested output blocks
            if "output_text" in data:
                return data["output_text"].strip()
        except Exception:
            pass

        # fallback: best-effort extraction
        return str(data).strip()

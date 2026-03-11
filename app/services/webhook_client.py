"""Webhook client for sending async results back to NestJS backend."""

import hashlib
import hmac
import json
import logging
import time

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
MAX_RETRIES = 1


def _sign_payload(body: bytes) -> dict[str, str]:
    """Generate HMAC signature headers for outgoing webhook."""
    timestamp = str(int(time.time()))
    signature = hmac.new(
        settings.HMAC_SECRET.encode("utf-8"),
        timestamp.encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()
    return {"X-Signature": signature, "X-Timestamp": timestamp}


async def _post_webhook(path: str, data: dict) -> None:
    """POST JSON to the backend webhook endpoint with retry."""
    url = f"{settings.BACKEND_WEBHOOK_URL}{path}"
    body = json.dumps(data, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        **_sign_payload(body),
    }

    for attempt in range(1 + MAX_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                resp = await client.post(url, content=body, headers=headers)
                resp.raise_for_status()
                logger.info("Webhook delivered: %s -> %s", path, resp.status_code)
                return
        except Exception:
            if attempt < MAX_RETRIES:
                logger.warning("Webhook attempt %d failed for %s, retrying…", attempt + 1, path, exc_info=True)
            else:
                logger.error("Webhook delivery failed after %d attempts: %s", attempt + 1, path, exc_info=True)
                raise


async def send_character_response(data: dict) -> None:
    """Send character generation result to NestJS."""
    await _post_webhook("/webhook/character-response", data)


async def send_image_response(data: dict) -> None:
    """Send image generation result to NestJS."""
    await _post_webhook("/webhook/image-response", data)

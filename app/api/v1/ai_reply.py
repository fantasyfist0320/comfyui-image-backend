import os
from fastapi import APIRouter, Depends, Request, Body
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.schemas.ai_reply import AIReplyRequest, AIReplyResponse
from app.core.security import verify_hmac_signature
from app.services.ai_reply_handler import AIReplyHandler


router = APIRouter()

# Check if HMAC verification is skipped (for local development)
SKIP_HMAC = os.environ.get("SKIP_HMAC_VERIFICATION", "false").lower() == "true"


@router.post(
    "/reply",
    response_model=AIReplyResponse,
    summary="Generate AI Reply",
    description="""
Generate an AI-powered reply for a fan message.

## Flow
1. **Intent Classification** - Determines fan's intent (flirt, question, compliment, etc.)
2. **Reply Generation** - Creates persona-aware response using conversation context
3. **Risk Assessment** - Evaluates content safety (LOW/MED/HIGH)
4. **Decision Making** - Determines action (RESPOND, HANDOFF, REFUSE, etc.)

## Authentication
Requires HMAC-SHA256 signature verification via headers:
- `X-Signature`: HMAC-SHA256(secret, timestamp + body) as hex
- `X-Timestamp`: Unix timestamp in seconds

Set `SKIP_HMAC_VERIFICATION=true` environment variable to bypass for development.

## Idempotency
Requests with the same `request_id` return cached responses, ensuring safe retries.
    """,
    responses={
        200: {
            "description": "AI reply generated successfully",
            "model": AIReplyResponse
        },
        401: {
            "description": "Authentication failed - invalid or missing HMAC signature",
            "content": {
                "application/json": {
                    "example": {"detail": "Missing signature headers (X-Signature, X-Timestamp)"}
                }
            }
        },
        422: {
            "description": "Validation error - invalid request payload"
        },
        500: {
            "description": "Internal server error - AI service unavailable"
        }
    }
)
async def ai_reply(
    request: Request,
    payload: AIReplyRequest = Body(...),
    db: Session = Depends(get_db)
):
    """
    Generate AI reply for a fan message.

    This endpoint is called by NestJS when a fan sends a message
    and the creator has AI mode enabled.
    """
    # When HMAC is enabled, verify signature first
    if not SKIP_HMAC:
        await verify_hmac_signature(request)

    # Get raw request for audit logging
    raw_request = payload.model_dump_json()

    # Process request using the handler
    handler = AIReplyHandler(db)
    response = await handler.process_request(payload, raw_request=raw_request)

    return response

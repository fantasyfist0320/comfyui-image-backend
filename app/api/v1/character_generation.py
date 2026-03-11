"""HTTP endpoint for async character generation with webhook callback."""

import logging
import os

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.security import verify_hmac_signature
from app.db.schemas.character_generation import CharacterGenerationRequest, CharacterGenerationResponse
from app.services.character_generation_handler import CharacterGenerationHandler
from app.services import webhook_client

logger = logging.getLogger(__name__)
router = APIRouter()

SKIP_HMAC = os.environ.get("SKIP_HMAC_VERIFICATION", "false").lower() == "true"


async def _process_and_callback(request: CharacterGenerationRequest) -> None:
    """Background task: run generation then POST result to NestJS."""
    try:
        handler = CharacterGenerationHandler()
        response = await handler.process_request(request)
        await webhook_client.send_character_response(response.model_dump(by_alias=True))
    except Exception:
        logger.error(
            "Character generation background task failed for request_id=%s",
            request.request_id,
            exc_info=True,
        )


@router.post(
    "/generate",
    status_code=202,
    summary="Generate Character Images (async)",
    description="Accepts a character generation request, processes in background, "
    "and sends the result via webhook callback to the NestJS backend.",
)
async def generate_character(
    request: Request,
    payload: CharacterGenerationRequest = Body(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    if not SKIP_HMAC:
        await verify_hmac_signature(request)

    background_tasks.add_task(_process_and_callback, payload)

    return JSONResponse(
        status_code=202,
        content={"status": "accepted", "requestId": payload.request_id},
    )


@router.post(
    "/generate-debug",
    response_model=CharacterGenerationResponse,
    summary="Generate Character Images (debug/sync)",
    description="""
**Development only — only works when `SKIP_HMAC_VERIFICATION=true`.**

Runs the full character generation pipeline synchronously and returns the complete
result directly in the response. No webhook callback is made.

Use this to test the RunPod integration without a running NestJS backend.
Each image in the response includes `outputUrl` and `promptUsed` so you can
see exactly what was generated per slot.
    """,
)
async def generate_character_debug(
    payload: CharacterGenerationRequest = Body(...),
):
    if not SKIP_HMAC:
        raise HTTPException(
            status_code=403,
            detail="Debug endpoint is only available when SKIP_HMAC_VERIFICATION=true."
        )

    handler = CharacterGenerationHandler()
    return await handler.process_request(payload)

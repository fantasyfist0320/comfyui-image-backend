"""HTTP endpoint for async image generation with webhook callback."""

import logging
import os

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.security import verify_hmac_signature
from app.db.schemas.image_generation import ImageGenerationRequest, ImageGenerationResponse
from app.services.image_generation_handler import ImageGenerationHandler
from app.services import webhook_client

logger = logging.getLogger(__name__)
router = APIRouter()

SKIP_HMAC = os.environ.get("SKIP_HMAC_VERIFICATION", "false").lower() == "true"


async def _process_and_callback(request: ImageGenerationRequest) -> None:
    """Background task: run generation then POST result to NestJS."""
    try:
        handler = ImageGenerationHandler()
        response = await handler.process_request(request)
        await webhook_client.send_image_response(response.model_dump(by_alias=True))
    except Exception:
        logger.error(
            "Image generation background task failed for request_id=%s",
            request.request_id,
            exc_info=True,
        )


@router.post(
    "/generate",
    status_code=202,
    summary="Generate Image (async)",
    description="Accepts an image generation request, processes in background, "
    "and sends the result via webhook callback to the NestJS backend.",
)
async def generate_image(
    request: Request,
    payload: ImageGenerationRequest = Body(...),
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
    response_model=ImageGenerationResponse,
    summary="Generate Image (debug/sync)",
    description="""
**Development only — only works when `SKIP_HMAC_VERIFICATION=true`.**

Runs the full generation pipeline synchronously and returns the complete result
directly in the response. No webhook callback is made.

Use this to test the RunPod integration without a running NestJS backend.
The response includes `outputUrl` (final image URL), `runpodJobId`,
`contentType`, and `enrichedPrompt` so you can see every step.
    """,
)
async def generate_image_debug(
    payload: ImageGenerationRequest = Body(...),
):
    if not SKIP_HMAC:
        raise HTTPException(
            status_code=403,
            detail="Debug endpoint is only available when SKIP_HMAC_VERIFICATION=true."
        )

    handler = ImageGenerationHandler()
    return await handler.process_request(payload)

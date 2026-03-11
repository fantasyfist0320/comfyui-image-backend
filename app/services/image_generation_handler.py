"""Orchestrates single image generation with SFW/NSFW routing."""

import asyncio
import logging

from app.db.schemas.image_generation import (
    ImageGenerationRequest,
    ImageGenerationResponse,
)
from app.integrations.runpod.client import RunpodClient
from app.integrations.xai.image_prompt_service import ImagePromptService

logger = logging.getLogger(__name__)

POLL_INTERVAL = 3
MAX_POLL_ATTEMPTS = 200  # ~10 min (accounts for RunPod cold start)

DEFAULT_NEGATIVE_PROMPT = (
    "paint, blurry, extra limbs, low resolution, cartoon, anime, "
    "plastic skin, grainy, noisy, watermarks, text, bad anatomy, "
    "unnatural pose, artifacts"
)


class ImageGenerationHandler:

    def __init__(self):
        self.prompt_service = ImagePromptService()

    async def process_request(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        logger.info("Processing image generation request_id=%s", request.request_id)

        content_type = None
        enriched_prompt = None
        job_id = None

        try:
            analysis = await self.prompt_service.analyze_and_enrich_prompt(
                user_prompt=request.prompt
            )
            # TODO: re-enable NSFW routing once NSFW endpoint is ready
            # content_type = analysis.content_type
            content_type = "sfw"
            enriched_prompt = analysis.enriched_prompt
            logger.info("Prompt classified as %s (NSFW routing disabled — forced sfw)", analysis.content_type)

            runpod = RunpodClient.for_content_type(content_type)

            payload = {
                "input_image_url": request.body_image_url,
                "output_upload_url": request.upload_url,
                "prompt": enriched_prompt,
                "negative_prompt": DEFAULT_NEGATIVE_PROMPT,
                "width": request.width,
                "height": request.height,
                "seed": request.seed,
            }

            run_result = await runpod.run(payload)
            job_id = run_result.get("id")
            logger.info("Submitted RunPod job %s", job_id)

            output_url = await self._poll_job(runpod, job_id)
            logger.info("RunPod job %s completed — output_url=%s", job_id, output_url)

            return ImageGenerationResponse(
                request_id=request.request_id,
                creator_id=request.creator_id,
                character_id=request.character_id,
                status="success",
                content_type=content_type,
                enriched_prompt=enriched_prompt,
                output_url=output_url,
                runpod_job_id=job_id,
                reason=None,
            )

        except Exception as e:
            logger.error("Image generation failed: %s", e, exc_info=True)
            return ImageGenerationResponse(
                request_id=request.request_id,
                creator_id=request.creator_id,
                character_id=request.character_id,
                status="error",
                content_type=content_type,
                enriched_prompt=enriched_prompt,
                output_url=None,
                runpod_job_id=job_id,
                reason=str(e),
            )

    async def _poll_job(self, runpod: RunpodClient, job_id: str) -> str:
        """Poll until the RunPod job finishes. Returns the output URL."""
        for attempt in range(MAX_POLL_ATTEMPTS):
            resp = await runpod.status(job_id)
            status = resp.get("status")

            if status == "COMPLETED":
                output = resp.get("output", {})
                if isinstance(output, dict):
                    if output.get("error"):
                        raise RuntimeError(f"Worker error: {output['error']}")
                    if output.get("output_url"):
                        return output["output_url"]
                raise RuntimeError(f"Unexpected output from RunPod: {output}")

            if status == "FAILED":
                raise RuntimeError(f"RunPod job {job_id} failed: {resp.get('error', 'unknown')}")

            if status not in ("IN_QUEUE", "IN_PROGRESS"):
                logger.warning("Unexpected RunPod status %s for job %s", status, job_id)
            else:
                elapsed = attempt * POLL_INTERVAL
                logger.info("Job %s — status=%s elapsed=%ds", job_id, status, elapsed)

            await asyncio.sleep(POLL_INTERVAL)

        raise TimeoutError(f"RunPod job {job_id} timed out after {MAX_POLL_ATTEMPTS * POLL_INTERVAL}s")

"""Orchestrates character generation — 5 concurrent images from a bio."""

import asyncio
import logging
from typing import Optional, List
from dataclasses import dataclass

from app.db.schemas.character_generation import (
    CharacterGenerationRequest,
    CharacterGenerationResponse,
    GeneratedImage,
    PresignedUrl,
)
from app.integrations.runpod.client import RunpodClient
from app.integrations.xai.character_prompt_service import CharacterPromptService

logger = logging.getLogger(__name__)

POLL_INTERVAL = 3
MAX_POLL_ATTEMPTS = 200  # ~10 min (accounts for RunPod cold start)

DEFAULT_NEGATIVE_PROMPT = (
    "paint, blurry, extra limbs, low resolution, cartoon, anime, "
    "plastic skin, grainy, noisy, watermarks, text, bad anatomy, "
    "unnatural pose, artifacts"
)


@dataclass
class GenerationTask:
    index: int
    presigned_url: PresignedUrl
    prompt: str = ""
    seed: Optional[int] = None
    runpod_job_id: Optional[str] = None
    output_url: Optional[str] = None
    error: Optional[str] = None
    success: bool = False


class CharacterGenerationHandler:

    def __init__(self):
        self.runpod = RunpodClient.for_content_type("sfw")
        self.prompt_service = CharacterPromptService()

    async def process_request(self, request: CharacterGenerationRequest) -> CharacterGenerationResponse:
        logger.info("Processing character generation character_id=%s", request.character_id)

        try:
            prompts = await self.prompt_service.generate_character_prompts(
                bio=request.bio, num_prompts=5,
            )
            logger.info("Generated %d prompts from bio", len(prompts))

            tasks = self._create_tasks(request, prompts)
            await self._submit_jobs(tasks, request)
            await self._poll_jobs(tasks)

            return self._build_response(request, tasks)

        except Exception as e:
            logger.error("Character generation failed: %s", e, exc_info=True)
            return CharacterGenerationResponse(
                character_id=request.character_id,
                creator_id=request.creator_id,
                status="error",
                reason=str(e),
                images=[],
                successful_count=0,
                failed_count=5,
            )

    def _create_tasks(self, request: CharacterGenerationRequest, prompts: List[str]) -> List[GenerationTask]:
        tasks = []
        for i, upload_url in enumerate(request.upload_urls):
            seed = None
            if request.seed_base is not None:
                seed = request.seed_base + upload_url.index

            tasks.append(GenerationTask(
                index=upload_url.index,
                presigned_url=upload_url,
                prompt=prompts[i] if i < len(prompts) else prompts[-1],
                seed=seed,
            ))
        return tasks

    async def _submit_jobs(self, tasks: List[GenerationTask], request: CharacterGenerationRequest):
        async def submit(task: GenerationTask):
            try:
                payload = {
                    "input_image_url": request.body_image_url,
                    "output_upload_url": task.presigned_url.url,
                    "prompt": task.prompt,
                    "negative_prompt": DEFAULT_NEGATIVE_PROMPT,
                    "width": request.width,
                    "height": request.height,
                    "seed": task.seed,
                }
                result = await self.runpod.run(payload)
                task.runpod_job_id = result.get("id")
                logger.info("Task %d: submitted job %s", task.index, task.runpod_job_id)
            except Exception as e:
                task.error = f"Submit failed: {e}"
                logger.error("Task %d: %s", task.index, task.error)

        await asyncio.gather(*[submit(t) for t in tasks])

    async def _poll_jobs(self, tasks: List[GenerationTask]):
        async def poll(task: GenerationTask):
            if task.error or not task.runpod_job_id:
                return
            try:
                task.output_url = await self._poll_job(task.runpod_job_id, task.index)
                task.success = True
            except Exception as e:
                task.error = str(e)
                logger.error("Task %d failed: %s", task.index, e)

        await asyncio.gather(*[poll(t) for t in tasks])

    async def _poll_job(self, job_id: str, index: int) -> str:
        for attempt in range(MAX_POLL_ATTEMPTS):
            resp = await self.runpod.status(job_id)
            status = resp.get("status")

            if status == "COMPLETED":
                output = resp.get("output", {})
                if isinstance(output, dict):
                    if output.get("error"):
                        raise RuntimeError(f"Worker error: {output['error']}")
                    if output.get("output_url"):
                        logger.info("Task %d: job %s completed — output_url=%s", index, job_id, output["output_url"])
                        return output["output_url"]
                raise RuntimeError(f"Unexpected output from RunPod: {output}")

            if status == "FAILED":
                raise RuntimeError(f"RunPod job {job_id} failed: {resp.get('error', 'unknown')}")

            if status not in ("IN_QUEUE", "IN_PROGRESS"):
                logger.warning("Task %d: unexpected status %s for job %s", index, status, job_id)
            else:
                elapsed = attempt * POLL_INTERVAL
                logger.info("Task %d: job %s — status=%s elapsed=%ds", index, job_id, status, elapsed)

            await asyncio.sleep(POLL_INTERVAL)

        raise TimeoutError(f"Job {job_id} timed out after {MAX_POLL_ATTEMPTS * POLL_INTERVAL}s")

    def _build_response(self, request: CharacterGenerationRequest, tasks: List[GenerationTask]) -> CharacterGenerationResponse:
        images = []
        successful = 0
        failed = 0

        for task in tasks:
            images.append(GeneratedImage(
                index=task.index,
                success=task.success,
                output_url=task.output_url if task.success else None,
                prompt_used=task.prompt if task.success else None,
                error=task.error,
            ))
            if task.success:
                successful += 1
            else:
                failed += 1

        if successful == len(tasks):
            status, reason = "success", None
        elif successful == 0:
            status, reason = "error", "All image generations failed"
        else:
            status, reason = "partial", f"{failed}/{len(tasks)} images failed"

        return CharacterGenerationResponse(
            character_id=request.character_id,
            creator_id=request.creator_id,
            status=status,
            reason=reason,
            images=images,
            successful_count=successful,
            failed_count=failed,
        )

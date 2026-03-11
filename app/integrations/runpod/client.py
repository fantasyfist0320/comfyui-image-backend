import os
import logging
import httpx
from typing import Any, Dict
from enum import Enum

logger = logging.getLogger(__name__)


class ContentType(Enum):
    """Content type for image generation routing."""
    SFW = "sfw"
    NSFW = "nsfw"
    DEFAULT = "default"


class RunpodClient:
    """
    RunPod API client with support for multiple endpoints.

    Supports routing to different endpoints based on content type:
    - RUNPOD_ENDPOINT_ID: Default endpoint (character generation, etc.)
    - RUNPOD_SFW_ENDPOINT_ID: SFW image generation endpoint
    - RUNPOD_NSFW_ENDPOINT_ID: NSFW image generation endpoint
    """

    def __init__(self, content_type: ContentType = ContentType.DEFAULT) -> None:
        self.api_key = os.environ["RUNPOD_API_KEY"]
        self.content_type = content_type
        self.endpoint_id = self._get_endpoint_id(content_type)
        self.base = f"https://api.runpod.ai/v2/{self.endpoint_id}"

    def _get_endpoint_id(self, content_type: ContentType) -> str:
        """Get the appropriate endpoint ID based on content type."""
        if content_type == ContentType.SFW:
            endpoint_id = os.environ.get("RUNPOD_SFW_ENDPOINT_ID")
            if not endpoint_id:
                logger.warning("RUNPOD_SFW_ENDPOINT_ID not set, falling back to default")
                endpoint_id = os.environ["RUNPOD_ENDPOINT_ID"]
            return endpoint_id

        elif content_type == ContentType.NSFW:
            endpoint_id = os.environ.get("RUNPOD_NSFW_ENDPOINT_ID")
            if not endpoint_id:
                logger.warning("RUNPOD_NSFW_ENDPOINT_ID not set, falling back to default")
                endpoint_id = os.environ["RUNPOD_ENDPOINT_ID"]
            return endpoint_id

        else:
            return os.environ["RUNPOD_ENDPOINT_ID"]

    @classmethod
    def for_content_type(cls, content_type_str: str) -> "RunpodClient":
        """
        Factory method to create a client for a specific content type.

        Args:
            content_type_str: "sfw" or "nsfw"

        Returns:
            RunpodClient configured for the appropriate endpoint
        """
        if content_type_str.lower() == "sfw":
            return cls(ContentType.SFW)
        elif content_type_str.lower() == "nsfw":
            return cls(ContentType.NSFW)
        else:
            return cls(ContentType.DEFAULT)

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    async def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Submit async job to RunPod. Returns {id, status} (IN_QUEUE, etc.)"""
        logger.info(f"Submitting job to RunPod endpoint: {self.endpoint_id}")
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"{self.base}/run",
                headers=self._headers(),
                json={"input": payload}
            )
            r.raise_for_status()
            return r.json()

    async def status(self, job_id: str) -> Dict[str, Any]:
        """Check job status."""
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.get(
                f"{self.base}/status/{job_id}",
                headers=self._headers()
            )
            r.raise_for_status()
            return r.json()

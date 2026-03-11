"""Schemas for single image generation via webhook."""

from typing import Optional
from pydantic import BaseModel, Field

from app.core.config import settings


class ImageGenerationRequest(BaseModel):
    """Request payload for single image generation task."""
    request_id: str = Field(
        ...,
        alias="requestId",
        description="Unique request ID for idempotency"
    )
    creator_id: str = Field(
        ...,
        alias="creatorId",
        description="Creator ID"
    )
    character_id: str = Field(
        ...,
        alias="characterId",
        description="Character ID"
    )

    # User's text prompt
    prompt: str = Field(..., description="User's text prompt for image generation")

    # Character reference images
    head_image_url: str = Field(
        ...,
        alias="headImageUrl",
        description="URL of character head/face reference image"
    )
    body_image_url: str = Field(
        ...,
        alias="bodyImageUrl",
        description="URL of character body reference image"
    )

    # Pre-signed URL for upload (single image)
    upload_url: str = Field(
        ...,
        alias="uploadUrl",
        description="Pre-signed URL for uploading generated image"
    )

    # Optional generation settings
    seed: Optional[int] = Field(default=None, description="Seed for reproducibility")
    width: int = Field(default=settings.IMAGE_DEFAULT_WIDTH, description="Image width")
    height: int = Field(default=settings.IMAGE_DEFAULT_HEIGHT, description="Image height")

    class Config:
        populate_by_name = True  # Allow both snake_case and camelCase


class ImageGenerationResponse(BaseModel):
    """Response payload for single image generation task."""
    request_id: str = Field(..., alias="requestId", description="Request ID")
    creator_id: str = Field(..., alias="creatorId", description="Creator ID")
    character_id: str = Field(..., alias="characterId", description="Character ID")
    status: str = Field(..., description="Status: success or error")
    content_type: Optional[str] = Field(
        default=None,
        alias="contentType",
        description="Content type: sfw or nsfw"
    )
    enriched_prompt: Optional[str] = Field(
        default=None,
        alias="enrichedPrompt",
        description="The enriched prompt used for generation"
    )
    output_url: Optional[str] = Field(
        default=None,
        alias="outputUrl",
        description="Final image URL returned by RunPod worker after upload"
    )
    runpod_job_id: Optional[str] = Field(
        default=None,
        alias="runpodJobId",
        description="RunPod job ID for tracking"
    )
    reason: Optional[str] = Field(default=None, description="Error reason if status is error")

    class Config:
        populate_by_name = True
        by_alias = True  # Serialize using camelCase

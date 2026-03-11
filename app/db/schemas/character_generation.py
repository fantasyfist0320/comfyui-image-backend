"""Schemas for character generation via webhook."""

from typing import List, Optional
from pydantic import BaseModel, Field

from app.core.config import settings


class PresignedUrl(BaseModel):
    """Pre-signed URL for uploading generated image."""
    url: str = Field(..., description="Pre-signed URL for upload")
    index: int = Field(..., description="Image index (0-4)")


class CharacterGenerationRequest(BaseModel):
    """Request payload for character generation task."""
    request_id: str = Field(
        ...,
        alias="requestId",
        description="Unique request ID for idempotency"
    )
    character_id: str = Field(
        ...,
        alias="characterId",
        description="Character ID"
    )
    creator_id: str = Field(
        ...,
        alias="creatorId",
        description="Creator ID"
    )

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

    # Character bio for prompt generation
    bio: str = Field(..., description="Character bio/description for generating varied prompts")

    # Pre-signed URLs for upload (5 URLs)
    upload_urls: List[PresignedUrl] = Field(
        ...,
        alias="uploadUrls",
        description="List of 5 pre-signed URLs for uploading generated images",
        min_length=5,
        max_length=5
    )

    # Optional generation settings
    seed_base: Optional[int] = Field(
        default=None,
        alias="seedBase",
        description="Base seed for reproducibility"
    )
    width: int = Field(default=settings.IMAGE_DEFAULT_WIDTH, description="Image width")
    height: int = Field(default=settings.IMAGE_DEFAULT_HEIGHT, description="Image height")

    class Config:
        populate_by_name = True  # Allow both snake_case and camelCase


class GeneratedImage(BaseModel):
    """Result of a single generated image."""
    index: int = Field(..., description="Image index (0-4)")
    success: bool = Field(..., description="Whether generation and upload succeeded")
    output_url: Optional[str] = Field(default=None, description="Final image URL returned by RunPod after upload")
    prompt_used: Optional[str] = Field(default=None, description="Prompt used for this image")
    error: Optional[str] = Field(default=None, description="Error message if failed")


class CharacterGenerationResponse(BaseModel):
    """Response payload for character generation task."""
    character_id: str = Field(..., description="Character ID")
    creator_id: str = Field(..., description="Creator ID")
    status: str = Field(..., description="Overall status: success, partial, or error")
    reason: Optional[str] = Field(default=None, description="Error reason if status is error")

    # Individual image results
    images: List[GeneratedImage] = Field(
        default_factory=list,
        description="Results for each generated image"
    )

    # Statistics
    successful_count: int = Field(default=0, description="Number of successfully generated images")
    failed_count: int = Field(default=0, description="Number of failed generations")

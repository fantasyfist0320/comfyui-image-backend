from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    PROJECT_NAME: str = "ComfyUI AI Service"
    API_V1_STR: str = "/api/v1"

    DATABASE_URL: str
    REDIS_URL: str

    # HMAC Security for NestJS integration
    HMAC_SECRET: str = "change_me"
    SKIP_HMAC_VERIFICATION: bool = False

    # xAI Grok settings
    XAI_API_KEY: Optional[str] = None
    XAI_MODEL: str = "grok-4"
    # Best model — reply generation only (call #2)
    CHAT_MODEL: str = "grok-4"
    # Cheaper/faster model — classify intent, assess risk, extract memory (calls #1, #3, #4)
    CHAT_UTILITY_MODEL: str = "grok-4-1-fast-reasoning"
    CHAT_MAX_TOKENS: int = 500
    CHAT_TEMPERATURE: float = 0.7

    # Backend webhook URL for async callbacks
    BACKEND_WEBHOOK_URL: str = "http://nestjs-backend:3000"

    # Image generation defaults
    IMAGE_DEFAULT_WIDTH: int = 1080
    IMAGE_DEFAULT_HEIGHT: int = 1920

    # RunPod
    RUNPOD_API_KEY: Optional[str] = None
    RUNPOD_ENDPOINT_ID: Optional[str] = None
    RUNPOD_SFW_ENDPOINT_ID: Optional[str] = None
    RUNPOD_NSFW_ENDPOINT_ID: Optional[str] = None
    RUNPOD_WEBHOOK_SECRET: str = "change_me"

    # S3
    S3_BUCKET: Optional[str] = None
    S3_REGION: str = "us-east-1"
    S3_PREFIX: str = "generated/"
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None

    class Config:
        env_file = ".env"


settings = Settings()

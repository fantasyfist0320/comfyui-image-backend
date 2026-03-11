from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.session import engine, SessionLocal
from app.db.base import Base
# Import models so SQLAlchemy registers them before create_all
from app.db.models import ai_model  # noqa: F401

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        Base.metadata.create_all(bind=engine)
    except Exception:
        logger.exception("[startup] Failed to run create_all : DB may be unavailable")

    try:
        from app.services.ai_model_seed_service import sync_ai_model_seeds
        db = SessionLocal()
        try:
            summary = sync_ai_model_seeds(db)
            logger.info(
                "[startup] AI model seed sync: "
                f"inserted={summary['inserted']} updated={summary['updated']} "
                f"skipped={summary['skipped']} errors={summary['errors']}"
            )
        finally:
            db.close()
    except Exception:
        logger.exception("[startup] AI model seed sync failed")

    yield


app = FastAPI(
    title="ComfyUI AI Service",
    description="""
## AI-Powered Chat Service for Content Creators

This API provides AI-generated responses for creator-fan conversations using xAI's Grok model.

### Features
- **Intent Classification**: Automatically classifies fan message intent
- **AI Reply Generation**: Generates contextual, persona-aware responses
- **Risk Assessment**: Evaluates conversation risk levels
- **Memory Management**: Maintains conversation context and fan preferences
- **Idempotency**: Supports request deduplication via request_id
- **AI Model Personas**: Dedicated chat system for ComfyUI AI models (W1, B5, L3, ...)

### Authentication
Most endpoints require HMAC-SHA256 signature verification:
- `X-Signature`: HMAC-SHA256 hex digest
- `X-Timestamp`: Unix timestamp (seconds)

Set `SKIP_HMAC_VERIFICATION=true` for local development.
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "ai", "description": "AI chat reply generation endpoints (real creators)"},
        {"name": "ai-models", "description": "AI model persona chat + management"},
        {"name": "characters", "description": "Character/persona management"},
        {"name": "character-generation", "description": "Async character image generation"},
        {"name": "image-generation", "description": "Async single image generation"},
        {"name": "webhook", "description": "RunPod webhook handlers"},
        {"name": "status", "description": "Service status endpoints"},
        {"name": "test", "description": "Test endpoints"},
    ]
)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(api_router, prefix=settings.API_V1_STR)

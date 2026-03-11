from fastapi import APIRouter
from . import test, status, characters, runpod_webhook, ai_reply
from . import character_generation, image_generation, ai_model_chat

api_router = APIRouter()
api_router.include_router(test.router, prefix="/test", tags=["test"])
api_router.include_router(status.router, prefix="/status", tags=["status"])
api_router.include_router(characters.router, prefix="/characters", tags=["characters"])
api_router.include_router(character_generation.router, prefix="/characters", tags=["character-generation"])
api_router.include_router(image_generation.router, prefix="/images", tags=["image-generation"])
api_router.include_router(ai_reply.router, prefix="/ai", tags=["ai"])
api_router.include_router(runpod_webhook.router, prefix="/webhook", tags=["webhook"])
api_router.include_router(ai_model_chat.router, prefix="/ai-models", tags=["ai-models"])


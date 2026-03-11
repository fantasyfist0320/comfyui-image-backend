import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Request, Body, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models.ai_model import AIModel
from app.db.schemas.ai_model_chat import (
    AIModelChatRequest,
    AIModelChatResponse,
    AIModelInfo,
    SystemPromptGenerateRequest,
    SystemPromptGenerateResponse,
    SystemPromptGenerateResult,
)
from app.core.security import verify_hmac_signature
from app.services.ai_model_chat_handler import AIModelChatHandler
from app.integrations.xai.ai_model_prompt_service import AIModelPromptService

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

@router.post(
    "/chat",
    response_model=AIModelChatResponse,
    summary="AI Model Chat",
    description="""
Send a fan message to a specific AI model persona and receive a character-aware reply.

## Key differences from the creator AI pilot endpoint
- Identified by `model_id` (e.g. `W1`, `B5`, `L3`) — not a creator ID
- No `CreatorAISettings` in the request — persona is pre-loaded from the DB
- Subscription context (`subscription_status`, `subscription_tier`) is passed per-request and stored as a snapshot

## Flow
1. Validate `model_id` exists and is active
2. Load pre-generated system prompt from `ai_models` table
3. Retrieve fan memory + conversation summary
4. Intent classification → Reply generation → Risk assessment + Memory extraction (parallel)
5. Persist audit record + update memory
6. Return response
    """,
)
async def ai_model_chat(
    request: Request,
    payload: AIModelChatRequest = Body(...),
    db: Session = Depends(get_db),
):
    await verify_hmac_signature(request)

    # Normalize model_id to uppercase so W1, w1, W1 all work
    payload.model_id = payload.model_id.upper()

    raw_request = payload.model_dump_json()
    handler = AIModelChatHandler(db)
    return await handler.process_request(payload, raw_request=raw_request)


# ---------------------------------------------------------------------------
# System Prompt Generation (admin — HMAC protected)
# ---------------------------------------------------------------------------

@router.post(
    "/generate-system-prompts",
    response_model=SystemPromptGenerateResponse,
    summary="Generate System Prompts",
    description="""
**Admin endpoint.** Calls xAI once per model to generate and store a rich,
character-specific system prompt.

After generation the prompts are saved to `ai_models.system_prompt` and reused
for ALL subsequent chats — no repeated xAI calls per chat.

- Pass `model_ids` to target specific models (e.g. `["W1", "B5"]`)
- Leave `model_ids` null to process all active models without a prompt
- Set `force_regenerate: true` to overwrite existing prompts

Requires the same HMAC-SHA256 authentication as the chat endpoint.
    """,
)
async def generate_system_prompts(
    request: Request,
    payload: SystemPromptGenerateRequest = Body(...),
    db: Session = Depends(get_db),
):
    await verify_hmac_signature(request)

    prompt_service = AIModelPromptService()

    query = db.query(AIModel)

    if payload.model_ids:
        # Normalize provided IDs to uppercase
        model_ids_upper = [mid.upper() for mid in payload.model_ids]
        query = query.filter(AIModel.id.in_(model_ids_upper))
    else:
        # No specific IDs — always restrict to active models
        query = query.filter(AIModel.is_active == True)
        if not payload.force_regenerate:
            # Only those without a prompt yet
            query = query.filter(AIModel.system_prompt.is_(None))

    models = query.all()
    total = len(models)
    results = []

    for model in models:
        if model.system_prompt and not payload.force_regenerate:
            results.append(SystemPromptGenerateResult(
                model_id=model.id,
                status="skipped",
                reason="system_prompt already exists",
            ))
            continue

        logger.info(f"[prompt_gen] Generating system prompt for {model.id} ({model.name})")
        generated = await prompt_service.generate_system_prompt(model)

        if generated:
            model.system_prompt = generated
            model.system_prompt_generated_at = datetime.utcnow()
            db.commit()
            results.append(SystemPromptGenerateResult(
                model_id=model.id,
                status="generated",
            ))
            logger.info(f"[prompt_gen] ✓ {model.id} done")
        else:
            results.append(SystemPromptGenerateResult(
                model_id=model.id,
                status="failed",
                reason="xAI returned no content",
            ))
            logger.error(f"[prompt_gen] ✗ {model.id} failed")

    generated_count = sum(1 for r in results if r.status == "generated")
    skipped_count = sum(1 for r in results if r.status == "skipped")
    failed_count = sum(1 for r in results if r.status == "failed")

    return SystemPromptGenerateResponse(
        total=total,
        generated=generated_count,
        skipped=skipped_count,
        failed=failed_count,
        results=results,
    )


# ---------------------------------------------------------------------------
# Model registry (read-only)
# ---------------------------------------------------------------------------

@router.get(
    "/models",
    response_model=List[AIModelInfo],
    summary="List AI Models",
    description="Returns all registered AI model personas with their status.",
)
def list_ai_models(
    category: Optional[str] = None,
    active_only: bool = True,
    db: Session = Depends(get_db),
):
    query = db.query(AIModel)
    if active_only:
        query = query.filter(AIModel.is_active == True)
    if category:
        query = query.filter(AIModel.category == category.upper())
    models = query.order_by(AIModel.category, AIModel.number).all()

    return [
        AIModelInfo(
            id=m.id,
            category=m.category,
            number=m.number,
            name=m.name,
            age=m.age,
            country=m.country,
            flag=m.flag,
            job=m.job,
            bio=m.bio,
            personality=m.personality,
            chat_style=m.chat_style,
            example_messages=m.example_messages,
            has_system_prompt=bool(m.system_prompt),
            is_active=m.is_active,
            version=m.version,
        )
        for m in models
    ]


@router.get(
    "/models/{model_id}",
    response_model=AIModelInfo,
    summary="Get AI Model",
)
def get_ai_model(model_id: str, db: Session = Depends(get_db)):
    model = db.query(AIModel).filter(AIModel.id == model_id.upper()).first()
    if not model:
        raise HTTPException(status_code=404, detail=f"Model '{model_id}' not found.")
    return AIModelInfo(
        id=model.id,
        category=model.category,
        number=model.number,
        name=model.name,
        age=model.age,
        country=model.country,
        flag=model.flag,
        job=model.job,
        bio=model.bio,
        personality=model.personality,
        chat_style=model.chat_style,
        example_messages=model.example_messages,
        has_system_prompt=bool(model.system_prompt),
        is_active=model.is_active,
        version=model.version,
    )

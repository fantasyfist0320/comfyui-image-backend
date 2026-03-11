import uuid
import json
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.schemas.characters import CharacterCreateRequest, CharacterCreateResponse
from app.workers.tasks.character_tasks import generate_character_portraits_stub
from app.db.session import get_db
from app.db.models.character import Character
from app.db.models.job import AIJob

router = APIRouter()


@router.post("", response_model=CharacterCreateResponse)
def create_character(
    payload: CharacterCreateRequest,
    db: Session = Depends(get_db),
):
    character_id = str(uuid.uuid4())

    # Create Character row
    db_character = Character(
        id=character_id,
        creator_id=payload.creator_id,
        name=payload.name,
        base_description=payload.base_description,
        seed_base=payload.seed_base,
        status="creating",
    )
    db.add(db_character)

    num_portraits = len(payload.emotions) * len(payload.makeup_styles)

    # Schedule Celery job
    async_result = generate_character_portraits_stub.delay(
        character_id=character_id,
        num_portraits=num_portraits,
    )

    # Track job in DB
    db_job = AIJob(
        task_id=async_result.id,
        job_type="character_portraits",
        status="PENDING",
        creator_id=payload.creator_id,
        character_id=character_id,
        payload=json.dumps({
            "emotions": payload.emotions,
            "makeup_styles": payload.makeup_styles,
        }),
    )
    db.add(db_job)

    db.commit()

    return CharacterCreateResponse(
        character_id=character_id,
        job_id=async_result.id,
        expected_portraits=num_portraits,
    )

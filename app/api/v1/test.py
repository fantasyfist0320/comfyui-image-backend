from fastapi import APIRouter
from pydantic import BaseModel
from app.workers.tasks.test_tasks import add

router = APIRouter()


class AddRequest(BaseModel):
    x: int
    y: int


class AddResponse(BaseModel):
    task_id: str


@router.post("/celery-add", response_model=AddResponse)
def celery_add(payload: AddRequest):
    # Enqueue Celery task
    result = add.delay(payload.x, payload.y)
    return AddResponse(task_id=result.id)

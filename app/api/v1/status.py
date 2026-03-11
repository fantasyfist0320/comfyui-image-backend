from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from celery.result import AsyncResult

from app.workers.celery_app import celery_app
from app.db.session import get_db
from app.db.models.job import AIJob

router = APIRouter()


class JobStatusResponse(BaseModel):
    task_id: str
    status: str
    result: str | None = None


@router.get("/job/{task_id}", response_model=JobStatusResponse)
def get_job_status(task_id: str, db: Session = Depends(get_db)):
    # 1) Try DB (AIJob table)
    job = db.query(AIJob).filter(AIJob.task_id == task_id).first()
    if job:
        return JobStatusResponse(
            task_id=task_id,
            status=job.status,
            result=job.result,
        )

    # 2) Fallback to Celery backend if job not tracked in DB
    res = AsyncResult(task_id, app=celery_app)
    result = None
    if res.successful():
        result = str(res.result)
    return JobStatusResponse(
        task_id=task_id,
        status=res.status,
        result=result,
    )

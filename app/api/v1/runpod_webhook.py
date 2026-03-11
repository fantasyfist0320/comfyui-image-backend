import json
from fastapi import APIRouter, Request, HTTPException, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models.job import AIJob

router = APIRouter()

@router.post("/runpod")
async def runpod_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.json()

    runpod_job_id = payload.get("id") or payload.get("jobId") or payload.get("job_id")
    status = payload.get("status")
    output = payload.get("output") or {}

    if not runpod_job_id:
        raise HTTPException(status_code=400, detail="Missing runpod job id")

    job = db.query(AIJob).filter(AIJob.task_id == runpod_job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Parse new worker output format: {"status": "success", "output_url": "..."} or {"error": "..."}
    if isinstance(output, dict) and output.get("error"):
        job.status = "FAILED"
        job.result = json.dumps({"error": output["error"]}, ensure_ascii=False)
    else:
        job.status = status or "COMPLETED"
        job.result = json.dumps(output, ensure_ascii=False)

    db.commit()

    return {"ok": True}

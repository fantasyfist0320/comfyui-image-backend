import time
import uuid
import json

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.db.models.job import AIJob
from app.db.models.character import Character


@celery_app.task(name="image.generate_character_portraits_stub", bind=True)
def generate_character_portraits_stub(self, character_id: str, num_portraits: int) -> dict:
    """
    Stub task that simulates generating N portraits for a character.
    Also updates AIJob + Character status in Postgres.
    """
    db = SessionLocal()
    task_id = self.request.id

    try:
        # Simulate a long-running SDXL process
        time.sleep(5)

        fake_urls = [
            f"https://example.com/char/{character_id}/portrait_{i}.png"
            for i in range(num_portraits)
        ]

        # Update AIJob row
        job = db.query(AIJob).filter(AIJob.task_id == task_id).first()
        if job:
            job.status = "SUCCESS"
            job.result = json.dumps({
                "character_id": character_id,
                "portraits": fake_urls,
            })

        # Update Character row
        character = db.query(Character).filter(Character.id == character_id).first()
        if character:
            character.status = "ready"

        db.commit()

        return {"character_id": character_id, "portraits": fake_urls}

    except Exception as e:
        db.rollback()

        # Mark job as FAILED in DB
        job = db.query(AIJob).filter(AIJob.task_id == task_id).first()
        if job:
            job.status = "FAILURE"
            job.result = json.dumps({"error": str(e)})
            db.commit()

        # Re-raise so Celery also knows it failed
        raise

    finally:
        db.close()

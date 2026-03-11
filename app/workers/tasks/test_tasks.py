from time import sleep
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.test_tasks.add")
def add(x: int, y: int) -> int:
    # Simulate slow work
    sleep(3)
    return x + y

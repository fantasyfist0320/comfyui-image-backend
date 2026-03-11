from celery import Celery
import os

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

celery_app = Celery(
    "comfyui_ai",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

# Explicit default queue
celery_app.conf.task_default_queue = "llm"

# All tasks now run on the llm queue (CPU worker)
celery_app.conf.task_routes = {
    "chat.*": {"queue": "llm"},
    "app.workers.tasks.test_tasks.*": {"queue": "llm"},
    "image.generate_character_portraits_stub": {"queue": "llm"},
}

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)

# Ensure the worker knows about all task modules under app.workers.tasks.*
celery_app.autodiscover_tasks(["app.workers"])

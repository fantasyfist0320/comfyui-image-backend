"""
AI Model Seed Service

Reads JSON seed files from app/seeds/ai_models/ and upserts them into
the ai_models table on every startup. JSON files are the source of truth;
the DB is a queryable cache of them.

Version bumping: the seed version field increments each time a file is
modified (detected by comparing bio/personality/chat_style hashes).
"""

import json
import hashlib
import logging
from pathlib import Path
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models.ai_model import AIModel

logger = logging.getLogger(__name__)

SEEDS_DIR = Path(__file__).parent.parent / "seeds" / "ai_models"


def _content_hash(data: dict) -> str:
    """Stable SHA-256 hash of the mutable bio content fields for change detection."""
    content = {
        "bio": data.get("bio"),
        "personality": data.get("personality"),
        "chat_style": data.get("chat_style"),
        "example_messages": data.get("example_messages"),
        "name": data.get("name"),
        "age": data.get("age"),
        "job": data.get("job"),
    }
    serialized = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode()).hexdigest()


def sync_ai_model_seeds(db: Session) -> dict:
    """
    Read all JSON seed files and upsert into ai_models table.
    - New models: INSERT
    - Existing models with changed content: UPDATE (bump version, clear system_prompt)
    - Existing models with unchanged content: SKIP

    Each file is processed in its own savepoint so a single bad file does not
    roll back successful inserts/updates for other models.

    Returns summary: {"inserted": N, "updated": N, "skipped": N, "errors": N}
    """
    if not SEEDS_DIR.exists():
        logger.warning(f"Seeds directory not found: {SEEDS_DIR}")
        return {"inserted": 0, "updated": 0, "skipped": 0, "errors": 0}

    seed_files = sorted(SEEDS_DIR.glob("*.json"))
    summary = {"inserted": 0, "updated": 0, "skipped": 0, "errors": 0}

    for seed_file in seed_files:
        try:
            with open(seed_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            model_id = data["id"]
            new_hash = _content_hash(data)

            existing: AIModel = db.query(AIModel).filter(
                AIModel.id == model_id
            ).first()

            if existing is None:
                # INSERT new model (no system_prompt yet — generated separately)
                record = AIModel(
                    id=model_id,
                    category=data["category"],
                    number=data["number"],
                    name=data["name"],
                    age=data["age"],
                    country=data["country"],
                    flag=data.get("flag"),
                    job=data["job"],
                    bio=data.get("bio"),
                    personality=data.get("personality"),
                    chat_style=data.get("chat_style"),
                    example_messages=data.get("example_messages"),
                    is_active=data.get("is_active", True),
                    version=1,
                    system_prompt=None,
                    system_prompt_generated_at=None,
                )
                db.add(record)
                db.commit()
                summary["inserted"] += 1
                logger.info(f"[seed] Inserted model {model_id}")

            else:
                existing_hash = _content_hash({
                    "bio": existing.bio,
                    "personality": existing.personality,
                    "chat_style": existing.chat_style,
                    "example_messages": existing.example_messages,
                    "name": existing.name,
                    "age": existing.age,
                    "job": existing.job,
                })

                if existing_hash != new_hash:
                    # Content changed — UPDATE and clear stale system_prompt
                    existing.category = data["category"]
                    existing.number = data["number"]
                    existing.name = data["name"]
                    existing.age = data["age"]
                    existing.country = data["country"]
                    existing.flag = data.get("flag")
                    existing.job = data["job"]
                    existing.bio = data.get("bio")
                    existing.personality = data.get("personality")
                    existing.chat_style = data.get("chat_style")
                    existing.example_messages = data.get("example_messages")
                    existing.is_active = data.get("is_active", True)
                    existing.version = (existing.version or 1) + 1
                    existing.system_prompt = None        # stale — must regenerate
                    existing.system_prompt_generated_at = None
                    existing.updated_at = datetime.utcnow()
                    db.commit()
                    summary["updated"] += 1
                    logger.info(
                        f"[seed] Updated model {model_id} "
                        f"(v{existing.version}) — system_prompt cleared"
                    )
                else:
                    summary["skipped"] += 1

        except Exception as e:
            db.rollback()
            logger.error(f"[seed] Failed to process {seed_file.name}: {e}", exc_info=True)
            summary["errors"] += 1

    logger.info(
        f"[seed] Sync complete — "
        f"inserted={summary['inserted']} updated={summary['updated']} "
        f"skipped={summary['skipped']} errors={summary['errors']}"
    )
    return summary

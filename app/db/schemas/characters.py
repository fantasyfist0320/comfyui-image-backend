from pydantic import BaseModel
from typing import List, Optional


class CharacterCreateRequest(BaseModel):
    creator_id: str
    name: str
    base_description: str
    seed_base: Optional[int] = None
    emotions: List[str] = ["happy", "surprised", "shy", "horny"]
    makeup_styles: List[str] = ["natural", "glam", "smoky", "cosplay", "bold"]


class CharacterCreateResponse(BaseModel):
    character_id: str
    job_id: str
    expected_portraits: int

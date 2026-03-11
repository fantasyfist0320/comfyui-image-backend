from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------

class AIModelMessage(BaseModel):
    sender: str          # "fan" | "model"
    text: str
    timestamp: Optional[str] = None


class AIModelChatRequest(BaseModel):
    request_id: str = Field(..., description="Idempotency key — NestJS generates per message")
    conversation_id: str
    model_id: str = Field(..., description="AI model identifier e.g. W1, B5, L3")
    fan_id: str

    trigger_message: AIModelMessage
    recent_messages: List[AIModelMessage] = Field(default_factory=list)

    # Subscription context — managed on NestJS, passed per request
    subscription_status: Optional[str] = Field(
        None,
        description="active | expired | trial"
    )
    subscription_tier: Optional[str] = Field(
        None,
        description="free | basic | premium | vip (tiers TBD by product)"
    )


# ---------------------------------------------------------------------------
# Response
# ---------------------------------------------------------------------------

class AIModelChatMessage(BaseModel):
    text: str
    typing_delay_ms: int = Field(
        ...,
        description="Milliseconds the client should show typing indicator before displaying this message"
    )


class AIModelHandoffInfo(BaseModel):
    needed: bool = False
    reason: str = ""


class AIModelMemoryUpdates(BaseModel):
    rolling_summary: Optional[str] = None
    fan_memory_patch: Optional[Dict[str, Any]] = None
    open_loops_patch: Optional[List[str]] = None


class AIModelAuditInfo(BaseModel):
    chat_run_id: Optional[str] = None
    model_id: str
    xai_model: str


class AIModelChatResponse(BaseModel):
    decision: str = Field(..., description="RESPOND | HANDOFF | REFUSE | NOOP")
    risk_level: str = Field(..., description="LOW | MED | HIGH")
    intent: str
    messages: List[AIModelChatMessage] = Field(default_factory=list)
    handoff: AIModelHandoffInfo = Field(default_factory=AIModelHandoffInfo)
    memory_updates: AIModelMemoryUpdates = Field(default_factory=AIModelMemoryUpdates)
    audit: AIModelAuditInfo


# ---------------------------------------------------------------------------
# Admin: System Prompt Generation
# ---------------------------------------------------------------------------

class SystemPromptGenerateRequest(BaseModel):
    model_ids: Optional[List[str]] = Field(
        None,
        description="Specific model IDs to (re)generate prompts for e.g. ['W1', 'B5']. "
                    "Leave null to generate for ALL models that have no prompt yet."
    )
    force_regenerate: bool = Field(
        False,
        description="If true, regenerate even if a system_prompt already exists"
    )


class SystemPromptGenerateResult(BaseModel):
    model_id: str
    status: str            # "generated" | "skipped" | "failed"
    reason: Optional[str] = None


class SystemPromptGenerateResponse(BaseModel):
    total: int
    generated: int
    skipped: int
    failed: int
    results: List[SystemPromptGenerateResult]


# ---------------------------------------------------------------------------
# Admin: Model info
# ---------------------------------------------------------------------------

class AIModelInfo(BaseModel):
    id: str
    category: str
    number: int
    name: str
    age: int
    country: str
    flag: Optional[str]
    job: str
    bio: Optional[Dict[str, Any]]
    personality: Optional[Dict[str, Any]]
    chat_style: Optional[Dict[str, Any]]
    example_messages: Optional[List[str]]
    has_system_prompt: bool
    is_active: bool
    version: int

    class Config:
        from_attributes = True

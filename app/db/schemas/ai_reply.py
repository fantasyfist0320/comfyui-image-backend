from pydantic import BaseModel, Field
from typing import Optional, List


# Request schemas

class TriggerMessage(BaseModel):
    """The fan message that triggered this AI reply request."""
    message_id: str = Field(..., description="Unique identifier for the message")
    text: str = Field(..., description="The message content from the fan")
    created_at: str = Field(..., description="ISO 8601 timestamp when message was sent")


class RecentMessage(BaseModel):
    """A message from the recent conversation history."""
    message_id: str = Field(..., description="Unique identifier for the message")
    sender: str = Field(..., description="Who sent the message: fan, creator, or ai")
    text: str = Field(..., description="The message content")
    created_at: str = Field(..., description="ISO 8601 timestamp")


class CreatorAISettings(BaseModel):
    """AI behavior settings configured by the creator."""
    persona_description: Optional[str] = Field(
        None,
        description="Custom persona/character description for the AI to embody"
    )
    tone: Optional[str] = Field(
        "friendly",
        description="Conversation tone: friendly, flirty, professional, etc."
    )
    boundaries: Optional[List[str]] = Field(
        default_factory=list,
        description="Topics the AI should avoid discussing"
    )
    max_explicit_level: int = Field(
        1,
        ge=0,
        le=5,
        description="Maximum explicit content level (0=none, 5=maximum)"
    )


class FanMeta(BaseModel):
    """Metadata about the fan."""
    tier: str = Field("regular", description="Fan subscription tier: new, regular, or vip")
    locale: str = Field("en", description="Fan locale/language code")
    timezone: Optional[str] = Field(None, description="Fan timezone (e.g., America/New_York)")


class Policy(BaseModel):
    """Content policy settings."""
    explicit_level: str = Field("none", description="Allowed explicit content level: none, mild, moderate, explicit")
    disallowed: Optional[List[str]] = Field(
        default_factory=list,
        description="List of disallowed topics or keywords"
    )


class ModeSettings(BaseModel):
    """AI mode configuration."""
    ai_enabled: bool = Field(True, description="Whether AI replies are enabled")
    conversation_enabled: bool = Field(True, description="Whether conversation mode is active")


class AIReplyRequest(BaseModel):
    """Request payload for generating an AI reply."""
    request_id: str = Field(..., description="Unique request ID for idempotency. Same ID returns cached response.")
    conversation_id: str = Field(..., description="Unique conversation thread identifier")
    creator_id: str = Field(..., description="Creator unique identifier")
    fan_id: str = Field(..., description="Fan unique identifier")
    trigger_message: TriggerMessage = Field(..., description="The message to respond to")
    recent_messages: List[RecentMessage] = Field(
        default_factory=list,
        description="Recent conversation history for context (last 10 recommended)"
    )
    creator_ai_settings: CreatorAISettings = Field(
        default_factory=CreatorAISettings,
        description="Creator AI configuration"
    )
    fan_meta: FanMeta = Field(default_factory=FanMeta, description="Fan metadata")
    policy: Policy = Field(default_factory=Policy, description="Content policy settings")
    mode: ModeSettings = Field(default_factory=ModeSettings, description="AI mode settings")

    model_config = {
        "json_schema_extra": {
            "example": {
                "request_id": "req-uuid-12345",
                "conversation_id": "conv-abc123",
                "creator_id": "creator-xyz",
                "fan_id": "fan-456",
                "trigger_message": {
                    "message_id": "msg-001",
                    "text": "Hey, I love your content! can you tell me about your self a little bit?",
                    "created_at": "2024-01-15T10:30:00Z"
                },
                "recent_messages": [],
                "creator_ai_settings": {
                    "persona_description": "A friendly content creator",
                    "tone": "friendly",
                    "boundaries": [],
                    "max_explicit_level": 1
                },
                "fan_meta": {
                    "tier": "regular",
                    "locale": "en",
                    "timezone": "America/New_York"
                },
                "policy": {
                    "explicit_level": "none",
                    "disallowed": []
                },
                "mode": {
                    "ai_enabled": True,
                    "conversation_enabled": True
                }
            }
        }
    }


# Response schemas

class AIMessage(BaseModel):
    """A single AI-generated message."""
    text: str = Field(..., description="The message text content")
    typing_delay_ms: int = Field(
        1000,
        ge=0,
        description="Suggested delay before showing message (simulates typing)"
    )


class HandoffInfo(BaseModel):
    """Information about handoff to human creator."""
    needed: bool = Field(False, description="Whether handoff to human is recommended")
    reason: str = Field("", description="Reason for handoff recommendation")


class MemoryUpdates(BaseModel):
    """Memory updates to persist after this interaction."""
    rolling_summary: Optional[str] = Field(None, description="Updated conversation summary")
    fan_memory_patch: Optional[dict] = Field(None, description="Facts learned about the fan to remember")
    open_loops_patch: Optional[List[str]] = Field(None, description="Unresolved topics to follow up on")


class AuditInfo(BaseModel):
    """Audit trail information."""
    ai_run_id: str = Field(..., description="Unique identifier for this AI run")
    model: str = Field(..., description="AI model used for generation")


class AIReplyResponse(BaseModel):
    """Response from the AI reply endpoint."""
    decision: str = Field(
        ...,
        description="AI decision: RESPOND, ASK_CLARIFY, HANDOFF, REFUSE, or NOOP"
    )
    risk_level: str = Field(..., description="Assessed risk level: LOW, MED, or HIGH")
    intent: str = Field(
        ...,
        description="Classified intent: flirt, reassurance, explicit_request, custom_request, are_you_real, small_talk, compliment, question, other"
    )
    topics: List[str] = Field(
        default_factory=list,
        description="Topic tags describing what the fan's message is about. Format: category:subcategory. Examples: ['image:nude'], ['question:name', 'question:job']"
    )
    messages: List[AIMessage] = Field(
        default_factory=list,
        description="AI-generated messages to send (empty if decision is not RESPOND)"
    )
    handoff: HandoffInfo = Field(
        default_factory=HandoffInfo,
        description="Handoff recommendation details"
    )
    memory_updates: MemoryUpdates = Field(
        default_factory=MemoryUpdates,
        description="Memory updates to persist"
    )
    audit: AuditInfo = Field(..., description="Audit trail information")

    model_config = {
        "json_schema_extra": {
            "example": {
                "decision": "RESPOND",
                "risk_level": "LOW",
                "intent": "compliment",
                "messages": [
                    {
                        "text": "Thank you so much! That means a lot to me!",
                        "typing_delay_ms": 1200
                    }
                ],
                "handoff": {
                    "needed": False,
                    "reason": ""
                },
                "memory_updates": {
                    "rolling_summary": None,
                    "fan_memory_patch": None,
                    "open_loops_patch": None
                },
                "audit": {
                    "ai_run_id": "run-abc123",
                    "model": "grok-4"
                }
            }
        }
    }

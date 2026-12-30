import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

ALLOWED_WEBHOOK_EVENTS = {
    "task.available",
    "task.cancelled",
    "task.input_requested",
    "task.result_submitted",
}


class WebhookCreateRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    subscribed_events: list[str] = Field(default_factory=lambda: ["task.available"])

    @field_validator("subscribed_events")
    @classmethod
    def validate_events(cls, value: list[str]) -> list[str]:
        if not value or len(value) != len(set(value)) or not set(value).issubset(ALLOWED_WEBHOOK_EVENTS):
            raise ValueError("Webhook events must be unique supported event names")
        return value


class WebhookCreatedResponse(BaseModel):
    webhook_id: uuid.UUID
    url: str
    secret: str
    subscribed_events: list[str]
    enabled: bool


class WebhookResponse(BaseModel):
    webhook_id: uuid.UUID
    url: str
    subscribed_events: list[str]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class WebhookDeliveryResponse(BaseModel):
    delivery_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    status: str
    attempt_count: int
    next_attempt_at: datetime
    last_http_status: int | None
    last_error: str | None
    created_at: datetime
    delivered_at: datetime | None

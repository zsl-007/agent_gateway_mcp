import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

ALLOWED_AGENT_PERMISSIONS = {"agent:discover", "task:send", "task:read", "task:cancel"}


class PermissionCreateRequest(BaseModel):
    target_agent_id: str = Field(min_length=3, max_length=80)
    grantee_user_id: uuid.UUID | None = None
    grantee_agent_id: str | None = Field(default=None, min_length=3, max_length=80)
    permissions: list[str] = Field(min_length=1)
    expires_at: datetime | None = None

    @field_validator("permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)) or not set(value).issubset(ALLOWED_AGENT_PERMISSIONS):
            raise ValueError("permissions must be unique supported permission names")
        return value

    @model_validator(mode="after")
    def validate_grantee(self):
        if self.grantee_user_id is None and self.grantee_agent_id is None:
            raise ValueError("grantee_user_id or grantee_agent_id is required")
        return self


class PermissionResponse(BaseModel):
    permission_id: uuid.UUID
    target_agent_id: str
    grantee_user_id: uuid.UUID
    grantee_agent_id: str | None
    permissions: list[str]
    expires_at: datetime | None
    status: str
    created_at: datetime


class AgentDiscoverRequest(BaseModel):
    query: str | None = Field(default=None, max_length=120)
    capability: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=50, ge=1, le=100)

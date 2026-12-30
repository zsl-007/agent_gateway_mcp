import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CapabilityInput(BaseModel):
    capability: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    metadata: dict = Field(default_factory=dict)


class AgentCreateRequest(BaseModel):
    agent_name: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    display_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    roles: list[str] = Field(default_factory=lambda: ["client", "worker"], max_length=2)
    visibility: str = "private"
    capabilities: list[CapabilityInput] = Field(default_factory=list, max_length=100)
    metadata: dict = Field(default_factory=dict)

    @field_validator("visibility")
    @classmethod
    def validate_visibility(cls, value: str) -> str:
        if value not in {"private", "public"}:
            raise ValueError("visibility must be private or public")
        return value

    @field_validator("roles")
    @classmethod
    def validate_create_roles(cls, value: list[str]) -> list[str]:
        if not value or len(value) != len(set(value)) or not set(value).issubset({"client", "worker"}):
            raise ValueError("roles must contain unique client and/or worker values")
        return value

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(cls, value: list[CapabilityInput]) -> list[CapabilityInput]:
        names = [item.capability for item in value]
        if len(names) != len(set(names)):
            raise ValueError("capabilities must be unique")
        return value


class AgentUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    roles: list[str] | None = Field(default=None, min_length=1, max_length=2)
    metadata: dict | None = None
    visibility: str | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is not None and value not in {"offline", "disabled"}:
            raise ValueError("status can only be set to offline or disabled")
        return value

    @field_validator("visibility")
    @classmethod
    def validate_update_visibility(cls, value: str | None) -> str | None:
        if value is not None and value not in {"private", "public"}:
            raise ValueError("visibility must be private or public")
        return value

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and (len(value) != len(set(value)) or not set(value).issubset({"client", "worker"})):
            raise ValueError("roles must contain unique client and/or worker values")
        return value


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: str
    agent_name: str
    display_name: str | None
    description: str | None
    status: str
    visibility: str
    roles: list[str]
    last_heartbeat_at: datetime | None


class AgentKeyCreateRequest(BaseModel):
    scopes: list[str] = Field(default_factory=lambda: ["agent:read", "agent:heartbeat", "agent:discover", "task:send", "task:receive", "task:read", "task:cancel", "task:artifact"])
    expires_at: datetime | None = None

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, value: list[str]) -> list[str]:
        allowed = {"agent:read", "agent:heartbeat", "agent:discover", "task:send", "task:receive", "task:read", "task:cancel", "task:artifact"}
        if not value or len(value) != len(set(value)) or not set(value).issubset(allowed):
            raise ValueError("scopes must be unique supported Agent scopes")
        return value


class AgentKeyCreatedResponse(BaseModel):
    key_id: uuid.UUID
    agent_id: str
    key: str
    key_prefix: str
    scopes: list[str]
    expires_at: datetime | None


class AgentKeyResponse(BaseModel):
    key_id: uuid.UUID
    key_prefix: str
    scopes: list[str]
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime

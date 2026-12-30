import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskCreateRequest(BaseModel):
    task_id: str | None = Field(default=None, min_length=3, max_length=100)
    to_agent_id: str = Field(min_length=3, max_length=80)
    clientid: str | None = Field(default=None, max_length=120)
    instruction: str = Field(min_length=1, max_length=20000)
    priority: int = Field(default=5, ge=0, le=9)
    timeout: int = Field(default=3600, ge=1, le=604800)
    deadline: datetime | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    metadata: dict = Field(default_factory=dict)


class TaskAgentRef(BaseModel):
    agent_id: str


class TaskResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    task_id: str
    clientid: str | None
    from_agent: TaskAgentRef = Field(alias="from")
    to_agent: TaskAgentRef = Field(alias="to")
    instruction: str
    status: str
    priority: int
    timeout: int
    attempt_count: int
    max_attempts: int
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    archived_at: datetime | None


class TaskClaimResponse(BaseModel):
    task: TaskResponse
    attempt_id: uuid.UUID
    attempt_number: int
    lease_token: str
    lease_until: datetime


class TaskLeaseRequest(BaseModel):
    lease_token: str = Field(min_length=20, max_length=200)


class TaskProgressRequest(TaskLeaseRequest):
    progress: dict
    message: str | None = Field(default=None, max_length=2000)


class TaskResumeRequest(BaseModel):
    input_response: dict


class TaskResultRequest(TaskLeaseRequest):
    attempt_id: uuid.UUID
    status: str
    result: dict | str | None = None
    error: dict | None = None
    input_request: dict | None = None
    artifacts: list[dict] = Field(default_factory=list)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in {"done", "failed", "needs_input"}:
            raise ValueError("status must be done, failed or needs_input")
        return value


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int

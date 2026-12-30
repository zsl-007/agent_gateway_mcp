import uuid

from fastapi import APIRouter

from app.dependencies import CurrentUser, DbSession
from app.models.permission import AgentPermission
from app.schemas.permission import PermissionCreateRequest, PermissionResponse
from app.services.permissions import create_permission, list_user_permissions, revoke_permission
from app.models.agent import Agent

router = APIRouter(prefix="/permissions", tags=["permissions"])


def serialize_permission(db: DbSession, item: AgentPermission) -> PermissionResponse:
    target = db.get(Agent, item.target_agent_id)
    grantee = db.get(Agent, item.grantee_agent_id) if item.grantee_agent_id else None
    return PermissionResponse(
        permission_id=item.id,
        target_agent_id=target.agent_id if target else str(item.target_agent_id),
        grantee_user_id=item.grantee_user_id,
        grantee_agent_id=grantee.agent_id if grantee else None,
        permissions=item.permissions,
        expires_at=item.expires_at,
        status=item.status,
        created_at=item.created_at,
    )


@router.post("", response_model=PermissionResponse, status_code=201)
def create(payload: PermissionCreateRequest, user: CurrentUser, db: DbSession) -> PermissionResponse:
    return serialize_permission(db, create_permission(db, user, payload))


@router.get("", response_model=list[PermissionResponse])
def list_mine(user: CurrentUser, db: DbSession) -> list[PermissionResponse]:
    return [serialize_permission(db, item) for item in list_user_permissions(db, user)]


@router.delete("/{permission_id}", status_code=204)
def revoke(permission_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    revoke_permission(db, user, permission_id)

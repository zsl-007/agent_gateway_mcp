import uuid

from fastapi import APIRouter, HTTPException

from app.dependencies import CurrentUser, DbSession
from app.models.agent import Agent
from app.schemas.webhook import (
    WebhookCreateRequest,
    WebhookCreatedResponse,
    WebhookDeliveryResponse,
    WebhookResponse,
)
from app.services.agents import get_owned_agent
from app.services.webhooks import create_webhook, disable_webhook, list_deliveries, list_webhooks

router = APIRouter(prefix="/agents/{agent_id}/webhooks", tags=["webhooks"])


@router.post("", response_model=WebhookCreatedResponse, status_code=201)
def create(
    agent_id: str, payload: WebhookCreateRequest, user: CurrentUser, db: DbSession
) -> WebhookCreatedResponse:
    agent = get_owned_agent(db, user, agent_id)
    webhook, secret = create_webhook(db, agent, payload)
    return WebhookCreatedResponse(
        webhook_id=webhook.id,
        url=webhook.url,
        secret=secret,
        subscribed_events=webhook.subscribed_events,
        enabled=webhook.enabled,
    )


@router.get("", response_model=list[WebhookResponse])
def list_for_agent(agent_id: str, user: CurrentUser, db: DbSession) -> list[WebhookResponse]:
    agent = get_owned_agent(db, user, agent_id)
    return [
        WebhookResponse(
            webhook_id=item.id,
            url=item.url,
            subscribed_events=item.subscribed_events,
            enabled=item.enabled,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in list_webhooks(db, agent)
    ]


@router.delete("/{webhook_id}", status_code=204)
def delete(
    agent_id: str, webhook_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    agent = get_owned_agent(db, user, agent_id)
    disable_webhook(db, agent, webhook_id)


@router.get("/{webhook_id}/deliveries", response_model=list[WebhookDeliveryResponse])
def deliveries(
    agent_id: str, webhook_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> list[WebhookDeliveryResponse]:
    agent = get_owned_agent(db, user, agent_id)
    return [
        WebhookDeliveryResponse(
            delivery_id=item.id,
            event_id=item.event_id,
            event_type=item.event_type,
            status=item.status,
            attempt_count=item.attempt_count,
            next_attempt_at=item.next_attempt_at,
            last_http_status=item.last_http_status,
            last_error=item.last_error,
            created_at=item.created_at,
            delivered_at=item.delivered_at,
        )
        for item in list_deliveries(db, agent, webhook_id)
    ]

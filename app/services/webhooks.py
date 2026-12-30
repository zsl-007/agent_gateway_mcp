import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.webhook_security import decrypt_webhook_secret, encrypt_webhook_secret, sign_webhook, validate_webhook_url
from app.models.agent import Agent
from app.models.webhook import AgentWebhook, WebhookDelivery
from app.models.user import User
from app.schemas.webhook import WebhookCreateRequest
from app.services.audit import record_audit

MAX_DELIVERY_ATTEMPTS = 8
MAX_DELIVERY_BATCH = 50


def create_webhook(db: Session, agent: Agent, payload: WebhookCreateRequest) -> tuple[AgentWebhook, str]:
    if agent.status == "disabled":
        raise HTTPException(status_code=409, detail="Cannot register a Webhook for a disabled Agent")
    validate_webhook_url(payload.url)
    secret = "whsec_" + secrets.token_urlsafe(32)
    webhook = AgentWebhook(
        agent_id=agent.id,
        url=payload.url,
        secret_ciphertext=encrypt_webhook_secret(secret),
        subscribed_events=payload.subscribed_events,
        enabled=True,
    )
    db.add(webhook)
    db.flush()
    record_audit(db, "webhook.created", "agent_webhook", webhook.id, actor_user_id=agent.owner_user_id, details={"agent_id": agent.agent_id, "url_host": webhook.url.split("/")[2]})
    db.commit()
    db.refresh(webhook)
    return webhook, secret


def list_webhooks(db: Session, agent: Agent) -> list[AgentWebhook]:
    return list(db.scalars(
        select(AgentWebhook).where(AgentWebhook.agent_id == agent.id).order_by(AgentWebhook.created_at.desc())
    ).all())


def disable_webhook(db: Session, agent: Agent, webhook_id: uuid.UUID) -> None:
    webhook = db.scalar(select(AgentWebhook).where(
        AgentWebhook.id == webhook_id,
        AgentWebhook.agent_id == agent.id,
    ))
    if webhook is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    webhook.enabled = False
    record_audit(db, "webhook.disabled", "agent_webhook", webhook.id, actor_user_id=agent.owner_user_id)
    db.commit()


def enqueue_agent_event(db: Session, agent: Agent, event_type: str, data: dict) -> uuid.UUID:
    event_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    envelope = {
        "event_id": str(event_id),
        "event_type": event_type,
        "created_at": now.isoformat(),
        "protocol_version": "1.0",
        "data": data,
    }
    webhooks = db.scalars(
        select(AgentWebhook).where(AgentWebhook.agent_id == agent.id, AgentWebhook.enabled.is_(True))
    ).all()
    for webhook in webhooks:
        if event_type not in webhook.subscribed_events:
            continue
        db.add(WebhookDelivery(
            webhook_id=webhook.id,
            event_id=event_id,
            event_type=event_type,
            payload=envelope,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
        ))
    return event_id


def list_deliveries(db: Session, agent: Agent, webhook_id: uuid.UUID) -> list[WebhookDelivery]:
    webhook = db.scalar(select(AgentWebhook).where(
        AgentWebhook.id == webhook_id,
        AgentWebhook.agent_id == agent.id,
    ))
    if webhook is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return list(db.scalars(
        select(WebhookDelivery).where(WebhookDelivery.webhook_id == webhook.id)
        .order_by(WebhookDelivery.created_at.desc()).limit(200)
    ).all())


def _schedule_retry(delivery: WebhookDelivery, now: datetime, error: str, http_status: int | None) -> None:
    delivery.last_error = error[:1000]
    delivery.last_http_status = http_status
    if delivery.attempt_count >= MAX_DELIVERY_ATTEMPTS:
        delivery.status = "failed"
        return
    delay = min(15 * (2 ** max(0, delivery.attempt_count - 1)), 3600) + secrets.randbelow(10)
    delivery.status = "retry"
    delivery.next_attempt_at = now + timedelta(seconds=delay)


def deliver_due_webhooks(db: Session, limit: int = 20) -> int:
    now = datetime.now(timezone.utc)
    deliveries = db.scalars(
        select(WebhookDelivery)
        .where(
            WebhookDelivery.status.in_(["pending", "retry"]),
            WebhookDelivery.next_attempt_at <= now,
        )
        .order_by(WebhookDelivery.next_attempt_at.asc())
        .limit(min(max(limit, 1), MAX_DELIVERY_BATCH))
        .with_for_update(skip_locked=True)
    ).all()

    delivered_count = 0
    for delivery in deliveries:
        webhook = db.get(AgentWebhook, delivery.webhook_id)
        if webhook is None or not webhook.enabled:
            delivery.status = "failed"
            delivery.last_error = "Webhook is disabled or no longer exists"
            continue
        owner_agent = db.get(Agent, webhook.agent_id)
        owner = db.get(User, owner_agent.owner_user_id) if owner_agent else None
        if owner is None or owner.status != "active" or owner_agent is None or owner_agent.status == "disabled":
            delivery.status = "failed"
            delivery.last_error = "Webhook owner account or Agent is unavailable"
            continue

        delivery.attempt_count += 1
        try:
            validate_webhook_url(webhook.url, resolve_dns=True)
            secret = decrypt_webhook_secret(webhook.secret_ciphertext)
        except Exception:
            delivery.status = "failed"
            delivery.last_error = "Webhook URL validation or secret decryption failed"
            continue

        try:
            body = json.dumps(delivery.payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
            timestamp = str(int(time.time()))
            signature = sign_webhook(secret, timestamp, body)
            headers = {
                "Content-Type": "application/json",
                "X-Agent-Gateway-Event-Id": str(delivery.event_id),
                "X-Agent-Gateway-Timestamp": timestamp,
                "X-Agent-Gateway-Signature": signature,
                "User-Agent": "AgentGateway-Webhook/1.0",
            }
            with httpx.Client(timeout=5.0, follow_redirects=False, trust_env=False) as client:
                with client.stream("POST", webhook.url, content=body, headers=headers) as response:
                    response_status = response.status_code
            delivery.last_http_status = response_status
            if 200 <= response_status < 300:
                delivery.status = "delivered"
                delivery.delivered_at = datetime.now(timezone.utc)
                delivery.last_error = None
                delivered_count += 1
            elif response_status == 429 or response_status >= 500:
                _schedule_retry(delivery, datetime.now(timezone.utc), f"Receiver returned HTTP {response_status}", response_status)
            else:
                delivery.status = "failed"
                delivery.last_error = f"Receiver returned non-retryable HTTP {response_status}"
        except httpx.HTTPError as exc:
            _schedule_retry(delivery, datetime.now(timezone.utc), f"{type(exc).__name__}: webhook delivery failed", None)
        except Exception as exc:
            _schedule_retry(delivery, datetime.now(timezone.utc), f"{type(exc).__name__}: webhook delivery failed", None)

    db.commit()
    return delivered_count

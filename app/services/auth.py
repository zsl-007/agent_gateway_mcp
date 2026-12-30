from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import create_session_token, hash_password, hash_token, verify_password
from app.models.user import User, UserSession
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.audit import record_audit

COOKIE_NAME = "ag_session"


def _issue_session(db: Session, user: User, response: Response) -> None:
    settings = get_settings()
    raw_token = create_session_token()
    now = datetime.now(timezone.utc)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(hours=settings.session_ttl_hours),
            created_at=now,
        )
    )
    record_audit(db, "user.session_created", "user", user.id, actor_user_id=user.id)
    db.commit()
    response.set_cookie(
        key=COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def register_user(db: Session, payload: RegisterRequest, response: Response) -> User:
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        status="active",
        system_role="user",
    )
    db.add(user)
    try:
        db.flush()
        record_audit(db, "user.registered", "user", user.id, actor_user_id=user.id)
        _issue_session(db, user, response)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username is already registered") from exc
    return user


def login_user(db: Session, payload: LoginRequest, response: Response) -> User:
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or user.status != "active" or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    record_audit(db, "user.login", "user", user.id, actor_user_id=user.id)
    _issue_session(db, user, response)
    return user


def logout_user(db: Session, token: str | None, response: Response) -> None:
    if token:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
            record_audit(db, "user.logout", "user", session.user_id, actor_user_id=session.user_id)
            db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")

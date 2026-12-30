from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.agent import Agent
from app.models.base import Base
from app.models.user import User
from app.services.agents import mark_stale_agents_offline


def test_stale_heartbeat_marks_only_online_agents_offline():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)

    with Session() as db:
        owner = User(username="heartbeat-owner", password_hash="unused", status="active", system_role="user")
        db.add(owner)
        db.flush()
        stale = Agent(
            owner_user_id=owner.id,
            agent_id="agt_stale",
            agent_name="stale",
            status="online",
            visibility="private",
            roles=["worker"],
            metadata_json={},
            last_heartbeat_at=now - timedelta(minutes=5),
        )
        fresh = Agent(
            owner_user_id=owner.id,
            agent_id="agt_fresh",
            agent_name="fresh",
            status="online",
            visibility="private",
            roles=["worker"],
            metadata_json={},
            last_heartbeat_at=now,
        )
        disabled = Agent(
            owner_user_id=owner.id,
            agent_id="agt_disabled",
            agent_name="disabled",
            status="disabled",
            visibility="private",
            roles=["worker"],
            metadata_json={},
            last_heartbeat_at=now - timedelta(days=1),
        )
        db.add_all([stale, fresh, disabled])
        db.commit()

        assert mark_stale_agents_offline(db) == 1
        db.refresh(stale)
        db.refresh(fresh)
        db.refresh(disabled)
        assert stale.status == "offline"
        assert fresh.status == "online"
        assert disabled.status == "disabled"

    engine.dispose()

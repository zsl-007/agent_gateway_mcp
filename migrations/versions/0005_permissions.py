"""Add Agent visibility and cross-user permission grants."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_permissions"
down_revision = "0004_webhooks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("visibility", sa.String(16), nullable=False, server_default="private"))

    op.create_table(
        "agent_permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("grantee_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("grantee_agent_id", postgresql.UUID(as_uuid=True)),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grantee_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grantee_agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "target_agent_id", "grantee_user_id", "grantee_agent_id",
            name="uq_agent_permission_grantee",
        ),
    )
    op.create_index("ix_agent_permissions_owner_user_id", "agent_permissions", ["owner_user_id"])
    op.create_index("ix_agent_permissions_target_agent_id", "agent_permissions", ["target_agent_id"])
    op.create_index("ix_agent_permissions_grantee_user_id", "agent_permissions", ["grantee_user_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_permissions_grantee_user_id", table_name="agent_permissions")
    op.drop_index("ix_agent_permissions_target_agent_id", table_name="agent_permissions")
    op.drop_index("ix_agent_permissions_owner_user_id", table_name="agent_permissions")
    op.drop_table("agent_permissions")
    op.drop_column("agents", "visibility")

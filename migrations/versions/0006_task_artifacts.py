"""Add local persistent task artifact metadata."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_task_artifacts"
down_revision = "0005_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("uploaded_by_agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(160), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_agent_id"], ["agents.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_task_artifacts_task_id", "task_artifacts", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_task_artifacts_task_id", table_name="task_artifacts")
    op.drop_table("task_artifacts")

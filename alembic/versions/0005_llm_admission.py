"""Shared model admission reservations."""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "llm_admissions",
        sa.Column("run_id", sa.UUID(), sa.ForeignKey("agent_runs.id"), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_llm_admissions_created_at", "llm_admissions", ["created_at"])


def downgrade():
    op.drop_table("llm_admissions")

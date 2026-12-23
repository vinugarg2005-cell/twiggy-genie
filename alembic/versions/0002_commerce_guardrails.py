"""Persist request restrictions, approval state and order timing snapshots."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column(
        "carts",
        sa.Column("constraints", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column("carts", sa.Column("budget_approval", JSONB))
    op.create_check_constraint(
        "approval_revision",
        "carts",
        "budget_approval IS NULL OR (budget_approval->>'revision')::int = revision",
    )
    op.add_column("orders", sa.Column("cancelled_at", sa.DateTime(timezone=True)))
    op.add_column("orders", sa.Column("eta_minutes", sa.Integer))
    op.add_column("orders", sa.Column("simulation_seconds", JSONB))
    for field in ("high_value_consented_at", "budget_approved_at", "invalidated_at"):
        op.add_column("order_confirmations", sa.Column(field, sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "high_value_consent",
        "order_confirmations",
        "high_value_consented_at IS NULL OR (consented_at IS NOT NULL AND "
        "high_value_consented_at >= consented_at AND consumed_at IS NOT NULL "
        "AND high_value_consented_at <= consumed_at)",
    )


def downgrade():
    op.drop_constraint("high_value_consent", "order_confirmations", type_="check")
    for field in ("high_value_consented_at", "budget_approved_at", "invalidated_at"):
        op.drop_column("order_confirmations", field)
    for field in ("simulation_seconds", "eta_minutes", "cancelled_at"):
        op.drop_column("orders", field)
    op.drop_constraint("approval_revision", "carts", type_="check")
    op.drop_column("carts", "budget_approval")
    op.drop_column("carts", "constraints")

from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Identified, Timestamped, money


class User(Identified, Timestamped, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(is_eval AND email IS NULL AND password_hash IS NULL) OR "
            "(NOT is_eval AND email IS NOT NULL AND password_hash IS NOT NULL)",
            name="credentials",
        ),
        CheckConstraint("email = lower(trim(email))", name="normalized_email"),
        CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')", name="diet"),
        CheckConstraint("default_budget > 0", name="budget"),
        Index("ix_eval_created", "created_at", postgresql_where=text("is_eval")),
    )

    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    is_eval: Mapped[bool] = mapped_column(default=False)
    diet: Mapped[str | None]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    city: Mapped[str | None]
    address: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    default_budget: Mapped[Decimal | None] = mapped_column(money)

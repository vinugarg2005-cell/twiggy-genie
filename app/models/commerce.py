from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Identified, Timestamped, money


class Cart(Identified, Timestamped, Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id"),
        UniqueConstraint("id", "user_id"),
        CheckConstraint("revision >= 0", name="revision"),
        CheckConstraint(
            "budget_approval IS NULL OR (budget_approval->>'revision')::int = revision",
            name="approval_revision",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    revision: Mapped[int] = mapped_column(default=0)
    constraints: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    budget_approval: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class CartItem(Identified, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"], ["carts.id", "carts.restaurant_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["restaurant_id", "dish_id"], ["dishes.restaurant_id", "dishes.id"]),
        UniqueConstraint("cart_id", "dish_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    cart_id: Mapped[UUID]
    restaurant_id: Mapped[str]
    dish_id: Mapped[str]
    quantity: Mapped[int]


class Order(Identified, Timestamped, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id"),
        UniqueConstraint("id", "user_id"),
        CheckConstraint("total >= 0 AND currency = 'INR'", name="amount"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str]
    total: Mapped[Decimal] = mapped_column(money)
    currency: Mapped[str] = mapped_column(default="INR")
    delivery_address: Mapped[dict] = mapped_column(JSONB)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    eta_minutes: Mapped[int | None]
    simulation_seconds: Mapped[list[int] | None] = mapped_column(JSONB)


class OrderItem(Identified, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(["order_id", "restaurant_id"], ["orders.id", "orders.restaurant_id"]),
        ForeignKeyConstraint(["restaurant_id", "dish_id"], ["dishes.restaurant_id", "dishes.id"]),
        CheckConstraint("quantity > 0 AND unit_price > 0", name="quantity_and_price"),
    )

    order_id: Mapped[UUID] = mapped_column(index=True)
    restaurant_id: Mapped[str]
    dish_id: Mapped[str]
    dish_name: Mapped[str]
    unit_price: Mapped[Decimal] = mapped_column(money)
    quantity: Mapped[int]


class OrderConfirmation(Identified, Base):
    __tablename__ = "order_confirmations"
    __table_args__ = (
        ForeignKeyConstraint(["cart_id", "user_id"], ["carts.id", "carts.user_id"]),
        ForeignKeyConstraint(["order_id", "user_id"], ["orders.id", "orders.user_id"]),
        Index(
            "uq_consumed_cart_revision",
            "cart_id",
            "cart_revision",
            unique=True,
            postgresql_where=text("consumed_at IS NOT NULL"),
        ),
        CheckConstraint("cart_revision >= 0 AND expires_at > created_at", name="validity"),
        CheckConstraint(
            "high_value_consented_at IS NULL OR (consented_at IS NOT NULL AND "
            "high_value_consented_at >= consented_at AND consumed_at IS NOT NULL "
            "AND high_value_consented_at <= consumed_at)",
            name="high_value_consent",
        ),
        CheckConstraint(
            "consented_at IS NULL OR (consented_at >= created_at AND consented_at < expires_at)",
            name="consent_time",
        ),
        CheckConstraint(
            "(consumed_at IS NULL AND order_id IS NULL) OR "
            "(consumed_at IS NOT NULL AND order_id IS NOT NULL AND consented_at IS NOT NULL "
            "AND consumed_at >= consented_at AND consumed_at < expires_at)",
            name="consumption",
        ),
    )

    user_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    cart_revision: Mapped[int]
    proposed_order: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    high_value_consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_id: Mapped[UUID | None] = mapped_column(unique=True)

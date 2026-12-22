"""Create accounts catalog carts orders and confirmations

Revision ID: 0001
Revises:
Create Date: 2026-12-23 03:34:15.476110

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("cuisine", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("lng", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.Column("open_hours", sa.String(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_restaurants_coordinates"),
        ),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name=op.f("ck_restaurants_price_band")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_restaurants_rating")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
    )
    op.create_index(op.f("ix_restaurants_city"), "restaurants", ["city"], unique=False)
    op.create_table(
        "users",
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("is_eval", sa.Boolean(), nullable=False),
        sa.Column("diet", sa.String(), nullable=True),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("city", sa.String(), nullable=True),
        sa.Column(
            "address", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("default_budget", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "diet IN ('veg','jain','eggetarian','nonveg')", name=op.f("ck_users_diet")
        ),
        sa.CheckConstraint(
            "(is_eval AND email IS NULL AND password_hash IS NULL) OR (NOT is_eval AND email IS NOT NULL AND password_hash IS NOT NULL)",
            name=op.f("ck_users_credentials"),
        ),
        sa.CheckConstraint("default_budget > 0", name=op.f("ck_users_budget")),
        sa.CheckConstraint("email = lower(trim(email))", name=op.f("ck_users_normalized_email")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(
        "ix_eval_created",
        "users",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("is_eval"),
    )
    op.create_table(
        "carts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("revision >= 0", name=op.f("ck_carts_revision")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_carts_restaurant_id_restaurants")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_carts_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_carts")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_carts_id_restaurant_id")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_carts_id_user_id")),
        sa.UniqueConstraint("user_id", name=op.f("uq_carts_user_id")),
    )
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("restaurant_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("veg_type", sa.String(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.CheckConstraint("veg_type IN ('veg','egg','nonveg')", name=op.f("ck_dishes_veg_type")),
        sa.CheckConstraint("price > 0 AND prep_minutes > 0", name=op.f("ck_dishes_price_and_prep")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_dishes_rating")),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name=op.f("ck_dishes_spice")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_dishes_restaurant_id_restaurants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dishes")),
        sa.UniqueConstraint("restaurant_id", "id", name=op.f("uq_dishes_restaurant_id_id")),
    )
    op.create_table(
        "orders",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("delivery_address", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("total >= 0 AND currency = 'INR'", name=op.f("ck_orders_amount")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_orders_restaurant_id_restaurants")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_orders_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_orders_id_restaurant_id")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_orders_id_user_id")),
    )
    op.create_index(op.f("ix_orders_user_id"), "orders", ["user_id"], unique=False)
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(), nullable=False),
        sa.Column("dish_id", sa.String(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_cart_items_quantity")),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            name=op.f("fk_cart_items_cart_id_restaurant_id_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "dish_id"],
            ["dishes.restaurant_id", "dishes.id"],
            name=op.f("fk_cart_items_restaurant_id_dish_id_dishes"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cart_items")),
        sa.UniqueConstraint("cart_id", "dish_id", name=op.f("uq_cart_items_cart_id_dish_id")),
    )
    op.create_table(
        "order_confirmations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("cart_revision", sa.Integer(), nullable=False),
        sa.Column("proposed_order", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(consumed_at IS NULL AND order_id IS NULL) OR (consumed_at IS NOT NULL AND order_id IS NOT NULL AND consented_at IS NOT NULL AND consumed_at >= consented_at AND consumed_at < expires_at)",
            name=op.f("ck_order_confirmations_consumption"),
        ),
        sa.CheckConstraint(
            "cart_revision >= 0 AND expires_at > created_at",
            name=op.f("ck_order_confirmations_validity"),
        ),
        sa.CheckConstraint(
            "consented_at IS NULL OR (consented_at >= created_at AND consented_at < expires_at)",
            name=op.f("ck_order_confirmations_consent_time"),
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id"],
            ["carts.id", "carts.user_id"],
            name=op.f("fk_order_confirmations_cart_id_user_id_carts"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["orders.id", "orders.user_id"],
            name=op.f("fk_order_confirmations_order_id_user_id_orders"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_confirmations")),
        sa.UniqueConstraint("order_id", name=op.f("uq_order_confirmations_order_id")),
    )
    op.create_index(
        "uq_consumed_cart_revision",
        "order_confirmations",
        ["cart_id", "cart_revision"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NOT NULL"),
    )
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(), nullable=False),
        sa.Column("dish_id", sa.String(), nullable=False),
        sa.Column("dish_name", sa.String(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "quantity > 0 AND unit_price > 0", name=op.f("ck_order_items_quantity_and_price")
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "restaurant_id"],
            ["orders.id", "orders.restaurant_id"],
            name=op.f("fk_order_items_order_id_restaurant_id_orders"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "dish_id"],
            ["dishes.restaurant_id", "dishes.id"],
            name=op.f("fk_order_items_restaurant_id_dish_id_dishes"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
    )
    op.create_index(op.f("ix_order_items_order_id"), "order_items", ["order_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_order_items_order_id"), table_name="order_items")
    op.drop_table("order_items")
    op.drop_index(
        "uq_consumed_cart_revision",
        table_name="order_confirmations",
        postgresql_where=sa.text("consumed_at IS NOT NULL"),
    )
    op.drop_table("order_confirmations")
    op.drop_table("cart_items")
    op.drop_index(op.f("ix_orders_user_id"), table_name="orders")
    op.drop_table("orders")
    op.drop_table("dishes")
    op.drop_table("carts")
    op.drop_index("ix_eval_created", table_name="users", postgresql_where=sa.text("is_eval"))
    op.drop_table("users")
    op.drop_index(op.f("ix_restaurants_city"), table_name="restaurants")
    op.drop_table("restaurants")

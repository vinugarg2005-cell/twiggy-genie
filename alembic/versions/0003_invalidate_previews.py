"""Retire outstanding previews when their underlying terms change, even if later restored."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        CREATE FUNCTION invalidate_checkout() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME = 'dishes' THEN
            UPDATE order_confirmations SET invalidated_at = clock_timestamp()
            WHERE consumed_at IS NULL AND invalidated_at IS NULL
              AND cart_id IN (SELECT cart_id FROM cart_items WHERE dish_id = NEW.id);
          ELSIF TG_TABLE_NAME = 'restaurants' THEN
            UPDATE order_confirmations SET invalidated_at = clock_timestamp()
            WHERE consumed_at IS NULL AND invalidated_at IS NULL
              AND cart_id IN (SELECT id FROM carts WHERE restaurant_id = NEW.id);
          ELSE
            UPDATE order_confirmations SET invalidated_at = clock_timestamp()
            WHERE consumed_at IS NULL AND invalidated_at IS NULL AND user_id = NEW.id;
          END IF;
          RETURN NEW;
        END $$;
    """)
    for table, fields in (
        (
            "dishes",
            [
                "price",
                "allergens",
                "jain_friendly",
                "veg_type",
                "prep_minutes",
                "spice_level",
                "name",
            ],
        ),
        ("restaurants", ["is_open", "city", "lat", "lng"]),
        ("users", ["diet", "allergens", "address", "city", "default_budget"]),
    ):
        changes = " OR ".join(f"OLD.{field} IS DISTINCT FROM NEW.{field}" for field in fields)
        op.execute(f"""CREATE TRIGGER retire_checkout AFTER UPDATE ON {table}
                       FOR EACH ROW WHEN ({changes}) EXECUTE FUNCTION invalidate_checkout()""")


def downgrade():
    for table in ("dishes", "restaurants", "users"):
        op.execute(f"DROP TRIGGER retire_checkout ON {table}")
    op.execute("DROP FUNCTION invalidate_checkout()")

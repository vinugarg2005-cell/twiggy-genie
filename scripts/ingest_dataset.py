"""Validate the official JSON catalog and upsert both files atomically."""

from pathlib import Path

from pydantic import TypeAdapter
from sqlalchemy import Connection, Table, or_
from sqlalchemy.dialects.postgresql import insert

from app.db.session import get_engine
from app.models import Dish, Restaurant
from app.schemas.catalog import DishRow, RestaurantRow

DATA = Path(__file__).resolve().parents[1] / "data"


def load_catalog(directory: Path):
    restaurants = TypeAdapter(list[RestaurantRow]).validate_json(
        (directory / "restaurants.json").read_bytes()
    )
    dishes = TypeAdapter(list[DishRow]).validate_json((directory / "dishes.json").read_bytes())
    for name, rows in (("restaurants", restaurants), ("dishes", dishes)):
        if not rows or len({row.id for row in rows}) != len(rows):
            raise ValueError(f"{name} must be nonempty with unique IDs")
    missing = {dish.restaurant_id for dish in dishes} - {r.id for r in restaurants}
    if missing:
        raise ValueError(f"Unknown restaurant IDs: {sorted(missing)}")
    return restaurants, dishes


def upsert(connection: Connection, table: Table, rows: list) -> int:
    statement = insert(table)
    changes = {c.name: statement.excluded[c.name] for c in table.c if not c.primary_key}
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.id],
        set_=changes,
        where=or_(*(table.c[k].is_distinct_from(v) for k, v in changes.items())),
    ).returning(table.c.id)
    return len(connection.scalars(statement, [row.model_dump() for row in rows]).all())


def ingest(connection: Connection, directory: Path = DATA) -> tuple[int, int]:
    restaurants, dishes = load_catalog(directory)
    return (
        upsert(connection, Restaurant.__table__, restaurants),
        upsert(connection, Dish.__table__, dishes),
    )


if __name__ == "__main__":
    with get_engine().begin() as connection:
        restaurant_count, dish_count = ingest(connection)
    print(f"Inserted or updated {restaurant_count} restaurants and {dish_count} dishes.")

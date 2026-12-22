import json
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.models import Dish, Restaurant
from scripts.ingest_dataset import DATA, ingest


def test_official_dataset_round_trip(connection):
    assert ingest(connection) == (120, 3000)
    assert ingest(connection) == (0, 0)
    for table in (Restaurant.__table__, Dish.__table__):
        source = json.loads((DATA / f"{table.name}.json").read_text(), parse_float=Decimal)
        actual = connection.execute(select(table).order_by(table.c.id)).mappings().all()
        assert actual == sorted(source, key=lambda row: row["id"])
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=1))
    assert ingest(connection) == (0, 1)
    assert connection.scalar(select(Dish.price).where(Dish.id == "D0001")) == 343


@pytest.mark.parametrize("problem", ["duplicate", "orphan", "spice"])
def test_invalid_dataset_rejected_before_writes(connection, tmp_path, problem):
    restaurant = json.loads((DATA / "restaurants.json").read_text())[0]
    dish = json.loads((DATA / "dishes.json").read_text())[0]
    dishes = [dish]
    if problem == "duplicate":
        dishes.append(dish)
    elif problem == "orphan":
        dish["restaurant_id"] = "R999"
    else:
        dish["spice_level"] = 6
    (tmp_path / "restaurants.json").write_text(json.dumps([restaurant]))
    (tmp_path / "dishes.json").write_text(json.dumps(dishes))
    with pytest.raises(ValueError):
        ingest(connection, tmp_path)
    assert connection.scalar(select(Restaurant.id)) is None


def test_failed_dish_write_rolls_back_restaurants(connection):
    # Simulate a database-side failure after a successful first batch.
    connection.exec_driver_sql("ALTER TABLE dishes ADD CHECK (price < 1)")
    with pytest.raises(IntegrityError), connection.begin_nested():
        ingest(connection)
    assert connection.scalar(select(Restaurant.id)) is None

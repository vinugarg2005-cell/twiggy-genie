from datetime import UTC, datetime, timedelta
from itertools import product

import pytest

from app.core.exceptions import CommerceError
from app.models import Dish, Order
from app.schemas.guardrails import Constraints
from app.services.guardrails import check_dish, merge
from app.services.simulator import status_at


@pytest.mark.parametrize(
    "diet,kind", list(product(["jain", "veg", "eggetarian", "nonveg"], ["veg", "egg", "nonveg"]))
)
def test_diet_matrix(diet, kind):
    allowed = {
        "jain": ["veg"],
        "veg": ["veg"],
        "eggetarian": ["veg", "egg"],
        "nonveg": ["veg", "egg", "nonveg"],
    }
    dish = Dish(veg_type=kind, jain_friendly=True, allergens=[])
    if kind in allowed[diet]:
        check_dish(dish, Constraints(diet=diet), 20)
    else:
        with pytest.raises(CommerceError, match="dietary"):
            check_dish(dish, Constraints(diet=diet), 20)


def test_jain_and_allergens():
    rules = merge(
        Constraints(diet="jain", exclude_allergens=["soy"], max_spice=0, max_budget=100),
        Constraints(diet="nonveg", exclude_allergens=["dairy"], max_spice=5, max_budget=300),
    )
    assert rules.max_budget == 100 and rules.max_spice == 0
    with pytest.raises(CommerceError, match="dietary"):
        check_dish(Dish(veg_type="veg", jain_friendly=False, allergens=[]), rules, 10)
    for allergen in ("soy", "dairy"):
        with pytest.raises(CommerceError, match="allergen"):
            check_dish(Dish(veg_type="veg", jain_friendly=True, allergens=[allergen]), rules, 10)


def test_simulator_skips_polling_intervals():
    start = datetime.now(UTC)
    order = Order(status="PLACED", created_at=start, simulation_seconds=[10, 20, 30, 40])
    assert status_at(order, start + timedelta(days=1)) == "DELIVERED"
    order.cancelled_at = start
    assert status_at(order, start + timedelta(days=1)) == "CANCELLED"

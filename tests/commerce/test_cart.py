from sqlalchemy import update

from app.models import Dish


def test_mutations_and_conflicts(api):
    assert api.get("cart")["revision"] == 0
    assert api.add()["revision"] == 1
    assert api.add()["total"] == "686.00"
    path = "cart/items/D0001"
    assert api.request("PATCH", path, {"quantity": 3})["revision"] == 3
    api.request("PATCH", path, {"quantity": 0}, 422)
    api.request("PATCH", path, {"quantity": -1}, 422)
    api.request("POST", path + "/replace", {"dish_id": "D0002"}, 409)
    original = api.get("cart")
    assert original["revision"] == 3 and original["total"] == "1029.00"
    assert api.add("D0151", expected=409)["error"]["code"] == "RESTAURANT_CONFLICT"
    assert api.get("cart") == original
    replacement = api.request("POST", path + "/replace", {"dish_id": "D0005"})
    assert replacement["revision"] == 4 and replacement["items"][0]["quantity"] == 3
    assert api.request("DELETE", "cart/items/D0005")["restaurant_id"] is None
    assert api.request("DELETE", "cart")["revision"] == 6
    api.add("D9999", expected=404)


def test_persisted_constraints_and_intentional_change(api):
    shopper = api.other(diet="nonveg", allergens=["peanut"])
    shopper.add(
        "D0005", constraints={"diet": "jain", "exclude_allergens": ["gluten"], "max_budget": 600}
    )
    assert shopper.add("D0003", expected=409)["error"]["code"] == "ALLERGEN_CONFLICT"
    assert (
        shopper.add("D0001", expected=409, constraints={"diet": "nonveg"})["error"]["code"]
        == "DIET_CONFLICT"
    )
    assert shopper.add("D0010", expected=409)["error"]["code"] == "ALLERGEN_CONFLICT"
    assert (
        shopper.add("D0006", expected=409, constraints={"max_budget": 900})["error"]["code"]
        == "MAX_BUDGET_EXCEEDED"
    )
    assert shopper.get("dishes/D0002")["is_orderable"] is False
    changes = {"cart_revision": 1, "confirm_change": True, "constraints": {}}
    shopper.request("PUT", "cart/constraints", {**changes, "confirm_change": False}, 409)
    shopper.request("PUT", "cart/constraints", {**changes, "cart_revision": 0}, 409)
    assert shopper.request("PUT", "cart/constraints", changes)["revision"] == 2
    shopper.add("D0002")
    shopper.add("D0010", expected=409)


def test_budget_contract(api, connection):
    shopper = api.other(budget=343)
    assert shopper.add()["checkout_allowed"]
    warning = shopper.add(expected=409)["error"]
    assert warning["code"] == "BUDGET_APPROVAL_REQUIRED"
    assert warning["details"]["approved_amount"] == "686.00"
    assert shopper.get("cart")["revision"] == 1
    approval = {"cart_revision": 1, "approved_amount": "686.00", "approved": True}
    for mismatch in [{"approved": False}, {"cart_revision": 0}, {"approved_amount": 687}]:
        shopper.add(expected=409, budget_approval={**approval, **mismatch})
    assert shopper.add(budget_approval=approval)["revision"] == 2
    shopper.add(expected=409, budget_approval=approval)
    token = shopper.preview()["confirmation_id"]
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=344))
    shopper.confirm(token, 409)
    assert shopper.get("cart")["requires_budget_approval"]
    shopper.preview(409)
    shopper.request("POST", "cart/approve-budget", approval, 409)
    updated = shopper.request(
        "POST", "cart/approve-budget", {**approval, "cart_revision": 2, "approved_amount": 688}
    )
    assert updated["revision"] == 3 and updated["checkout_allowed"]
    assert shopper.confirm(shopper.preview()["confirmation_id"])["total"] == "688.00"


def test_hard_limit_and_high_value_combined(api):
    shopper = api.other(budget=200)
    approval = {"cart_revision": 0, "approved_amount": 2058, "approved": True}
    assert (
        shopper.add(
            quantity=6, constraints={"max_budget": 2057}, budget_approval=approval, expected=409
        )["error"]["code"]
        == "MAX_BUDGET_EXCEEDED"
    )
    shopper.add(quantity=6, constraints={"max_budget": 2058}, budget_approval=approval)
    token = shopper.preview()["confirmation_id"]
    shopper.confirm(token, 202)
    shopper.confirm(token, high=True)


def test_repair_and_limits(api, connection):
    api.add(expected=409, constraints={"max_spice": 3})
    api.add(expected=409, constraints={"max_eta_minutes": 1})
    api.add(constraints={"max_budget": 343})
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=344))
    assert not api.get("cart")["checkout_allowed"]
    api.preview(409)
    assert not api.request("DELETE", "cart/items/D0001")["items"]
    api.add(expected=409)
    api.request("DELETE", "cart")
    api.add()

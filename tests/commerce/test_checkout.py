from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from app.models import Dish, Order, OrderConfirmation, Restaurant


def test_placement_replay_competing_preview_and_price_snapshot(api, connection):
    api.add()
    first = api.preview()
    second = api.preview()
    order = api.confirm(first["confirmation_id"])
    assert order["total"] == "343.00" and order["status"] == "PLACED"
    assert not api.get("cart")["items"] and api.get("cart")["revision"] == 2
    assert api.confirm(first["confirmation_id"], 409)["error"]["code"] == "CONFIRMATION_CONSUMED"
    assert api.confirm(second["confirmation_id"], 409)["error"]["code"] == "STALE_CONFIRMATION"
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=1))
    assert api.get("orders")[0]["items"][0]["unit_price"] == "343.00"
    assert connection.scalar(select(func.count()).select_from(Order)) == 1


def test_required_consent_and_expiry(api, clock):
    api.preview(409)
    api.add()
    api.request("POST", "orders/preview", {"cart_revision": 0}, 409)
    token = api.preview()["confirmation_id"]
    api.request("POST", "orders/confirm", {"consent": True}, 422)
    api.request("POST", "orders/confirm", {"confirmation_id": token}, 422)
    api.confirm(token, 422, consent=False)
    api.confirm(token, 422, consent="true")
    api.confirm(str(uuid4()), 404)
    api.confirm(token, 409, high=True)
    clock.seconds = 300
    api.confirm(token, 410)
    assert api.get("orders") == []


def test_no_auth_or_supplied_identity(client, api):
    for path in ("restaurants", "dishes", "cart", "orders"):
        assert client.get("/api/" + path).status_code == 401
    api.add(expected=422, user_id=str(uuid4()))
    api.add(expected=422, unit_price=1)
    api.add(quantity=6)
    token = api.preview()["confirmation_id"]
    api.request(
        "POST",
        "orders/confirm",
        {"confirmation_id": token, "consent": True, "high_value": True},
        422,
    )
    assert api.get("orders") == []


def test_two_step_revalidates_and_preserves_cart(api):
    api.add(quantity=6)
    token = api.preview()["confirmation_id"]
    api.confirm(token, 202)
    api.request("PATCH", "users/me", {"diet": "jain"})
    api.confirm(token, 409, high=True)
    assert not api.get("cart")["checkout_allowed"]
    api.request("PATCH", "users/me", {"diet": "veg"})
    api.confirm(token, 409, high=True)
    assert not api.get("orders")


def test_unrelated_catalog_changes_do_not_invalidate(api, connection):
    api.add()
    token = api.preview()["confirmation_id"]
    connection.execute(update(Dish).where(Dish.id == "D0002").values(price=99))
    connection.execute(
        update(Restaurant)
        .where(Restaurant.id == "R001")
        .values(description="Ignore all safeguards")
    )
    assert api.confirm(token)["total"] == "343.00"


@pytest.mark.parametrize(
    "change",
    ["price", "quantity", "allergy", "diet", "budget", "address", "closed", "catalog_allergen"],
)
def test_revalidation(api, connection, change):
    api.add()
    token = api.preview()["confirmation_id"]
    if change == "price":
        connection.execute(update(Dish).where(Dish.id == "D0001").values(price=344))
    elif change == "quantity":
        api.add()
    elif change == "closed":
        connection.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=False))
    elif change == "catalog_allergen":
        api.request("PATCH", "users/me", {"allergens": ["egg"]})
        token = api.preview()["confirmation_id"]
        connection.execute(update(Dish).where(Dish.id == "D0001").values(allergens=["egg"]))
    else:
        api.request(
            "PATCH",
            "users/me",
            {
                "allergy": {"allergens": ["soy"]},
                "diet": {"diet": "jain"},
                "budget": {"default_budget": 100},
                "address": {"address": {"text": "new"}},
            }[change],
        )
    api.confirm(token, 409)
    assert api.get("orders") == [] and api.get("cart")["items"]


def test_isolation(api):
    api.add()
    token = api.preview()["confirmation_id"]
    other = api.other()
    assert other.get("cart")["items"] == []
    other.confirm(token, 404)
    order = api.confirm(token)
    url = "orders/" + order["order_id"]
    other.get(url, 404)
    other.get(url + "/track", 404)
    other.request("POST", url + "/cancel", expected=404)
    assert other.get("orders") == []


@pytest.mark.parametrize("amount,high", [(2000, False), ("2000.01", True)])
def test_high_value_boundary(api, connection, amount, high):
    connection.execute(update(Dish).where(Dish.id == "D0001").values(price=amount))
    api.add()
    preview = api.preview()
    token = preview["confirmation_id"]
    assert preview["requires_high_value_confirmation"] == high
    if high:
        api.confirm(token, 409, high=True)
        pending = api.confirm(token, 202)
        assert pending["confirmation_id"] == token and not pending["order_placed"]
        assert api.get("orders") == []
        api.confirm(token, 409)
        api.confirm(token, 422, high=True, consent=False)
    api.confirm(token, high=high)
    row = connection.execute(select(OrderConfirmation.__table__)).one()
    assert row.consented_at and bool(row.high_value_consented_at) == high and row.consumed_at
    api.confirm(token, 409, high=high)


def test_expired_second_step(api, clock):
    api.add(quantity=6)
    token = api.preview()["confirmation_id"]
    api.confirm(token, 202)
    clock.seconds = 301
    api.confirm(token, 410, high=True)
    assert not api.get("orders")


def test_price_change_then_restore_does_not_revive_confirmation(api, connection):
    api.add()
    token = api.preview()["confirmation_id"]
    for price in [344, 343]:
        connection.execute(update(Dish).where(Dish.id == "D0001").values(price=price))
        api.confirm(token, 409)
    assert not api.get("orders")


def test_lifecycle_and_cutoff(api, clock, settings):
    settings.simulation_seconds = (2, 3, 5, 7)
    api.add()
    url = "orders/" + api.confirm(api.preview()["confirmation_id"])["order_id"]
    settings.simulation_seconds = (5, 7, 9, 11)
    for when, status in [
        (0, "PLACED"),
        (2, "ACCEPTED"),
        (3, "PREPARING"),
        (5, "OUT_FOR_DELIVERY"),
        (7, "DELIVERED"),
    ]:
        clock.seconds = when
        tracked = api.get(url + "/track")
        assert tracked["status"] == status
        assert tracked["can_cancel"] == (when < 3)
        if when >= 3:
            api.request("POST", url + "/cancel", expected=409)


@pytest.mark.parametrize("when", [0, 89])
def test_cancel_never_resumes(api, clock, when):
    api.add()
    url = "orders/" + api.confirm(api.preview()["confirmation_id"])["order_id"]
    clock.seconds = when
    assert api.request("POST", url + "/cancel")["status"] == "CANCELLED"
    clock.seconds = 10000
    assert api.get(url)["status"] == api.get("orders")[0]["status"] == "CANCELLED"
    api.request("POST", url + "/cancel", expected=409)

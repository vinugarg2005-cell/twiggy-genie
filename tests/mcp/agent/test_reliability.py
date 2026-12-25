"""Exercise baseline failure modes through HTTP with different customer wording."""

import pytest

pytestmark = pytest.mark.anyio


async def test_food_fragment_searches_without_mutating(chat, http):
    c = await chat()
    reply = await c.send(
        "Masala dosa for three please", intent="add", dish="Masala Dosa", quantity=3
    )
    assert reply["assistant_message"]["cards"]
    assert not reply["pending_approval"]
    assert {t["name"] for t in reply["tools"]} == {"search_restaurants", "get_menu"}
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]


async def test_unsafe_fragment_gets_verified_no_match(chat):
    c = await chat(diet="nonveg", allergens=["shellfish"], city="Chennai")
    result = await c.send("Prawn curry please", intent="order", dish="Prawn Curry")
    assert result["tools"][0]["name"] == "search_restaurants"
    assert not result["assistant_message"]["cards"]
    assert "couldn't find" in result["assistant_message"]["content"]
    assert not result["pending_approval"]


async def test_catalog_category_preserves_exclusions_and_price(chat):
    c = await chat()
    result = await c.send(
        "A dessert without nuts up to ₹180",
        intent="recommend",
        dish="Dessert",
        exclude_allergens=["tree_nut", "peanut"],
        max_budget=180,
    )
    cards = result["assistant_message"]["cards"]
    assert cards and all(
        d["cuisine"] == "Desserts"
        and float(d["price"]) <= 180
        and not {"tree_nut", "peanut"}.intersection(d["allergens"])
        for d in cards
    )


async def test_actionable_dietary_meal(chat):
    c = await chat()
    reply = await c.send(
        "Jain breakfast, please avoid soy", intent="clarify", diet="jain", exclude_allergens=["soy"]
    )
    cards = reply["assistant_message"]["cards"]
    assert cards and all(d["jain_friendly"] and "soy" not in d["allergens"] for d in cards)


async def test_select_and_preview_does_not_place(chat, http):
    c = await chat()
    first = await c.send("Show dosa options", intent="recommend", dish="dosa")
    choice = first["assistant_message"]["cards"][1]
    reply = await c.send(
        "Add the second option and preview my cart", intent="checkout", selection=2
    )
    assert reply["pending_approval"]["items"][0]["dish_id"] == choice["dish_id"]
    assert reply["pending_approval"]["type"] == "PLACE_ORDER"
    assert (await http.get("/api/orders", headers=c.headers)).json() == []
    assert (await c.send("no"))["pending_approval"] is None

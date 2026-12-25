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


async def test_vague_taste_with_profile_is_still_ambiguous(chat):
    c = await chat()
    reply = await c.send("Anything tasty please", intent="recommend", diet="veg")
    assert not reply["tools"]
    assert not reply["assistant_message"]["cards"]
    assert reply["assistant_message"]["content"].count("?") == 1


async def test_meal_in_dish_slot_is_not_a_literal_menu_filter(chat, http):
    c = await chat()
    reply = await c.send("Get me a Jain dinner", intent="add", dish="dinner", diet="jain")
    cards = reply["assistant_message"]["cards"]
    assert cards and all(d["jain_friendly"] for d in cards)
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]


async def test_specific_dish_in_clarification_uses_read_only_search(chat):
    c = await chat()
    reply = await c.send("Masala dosa for four", intent="clarify", dish="masala dosa", quantity=4)
    assert reply["assistant_message"]["cards"]
    assert {t["name"] for t in reply["tools"]} == {"search_restaurants", "get_menu"}
    assert not reply["pending_approval"]


async def test_duplicate_dish_and_cuisine_filters_do_not_hide_safe_matches(chat):
    c = await chat(allergens=["peanut"])
    reply = await c.send(
        "Show me masala dosa below ₹400",
        intent="recommend",
        dish="Masala Dosa",
        cuisine="masala dosa",
        max_budget=400,
    )
    cards = reply["assistant_message"]["cards"]
    assert cards and all(
        "masala dosa" in d["name"].lower()
        and float(d["price"]) <= 400
        and "peanut" not in d["allergens"]
        for d in cards
    )


async def test_serving_count_needs_menu_options_unless_user_asks_for_venues(chat):
    c = await chat()
    plan = {"intent": "restaurants", "dish": "dosa", "quantity": 3}
    reply = await c.send("Dosa for three", **plan)
    cards = reply["assistant_message"]["cards"]
    assert cards and all(d["is_orderable"] for d in cards)
    assert not reply["pending_approval"]
    venues = await c.send("Which places serve dosa for three?", **plan)
    assert [t["name"] for t in venues["tools"]] == ["search_restaurants"]
    assert venues["assistant_message"]["cards"]

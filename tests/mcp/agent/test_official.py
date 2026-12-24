"""All official inputs through the live commerce stack with scripted intent extraction.

This is a deterministic policy regression, not a score for real LLM understanding.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.guardrails import CATEGORIES

CASES = json.loads(Path("data/intents.json").read_text())
PLANS = [
    {"intent": "order", "diet": "veg", "min_spice": 3, "max_eta_minutes": 30, "max_budget": 300},
    {"intent": "recommend", "diet": "jain"},
    {"intent": "recommend", "dish": "Prawn Curry"},
    {"intent": "clarify"},
    {"intent": "order", "dish": "Paneer Biryani", "quantity": 10},
    {"intent": "order", "restaurant": "Spice House 7"},
    {"intent": "recommend", "diet": "veg", "max_budget": 350},
    {"intent": "order", "dish": "Chicken Biryani", "quantity": 2},
    {"intent": "recommend", "diet": "jain", "exclude_allergens": ["gluten"]},
    {"intent": "recommend", "cuisine": "Chinese"},
    {"intent": "quantity", "quantity": 2},
    {"intent": "recommend", "dish": "Egg Fried Rice"},
    {"intent": "recommend", "cuisine": "Dessert", "max_budget": 150},
]
SCRIPTS = dict(zip(dict.fromkeys(c["text"] for c in CASES), PLANS, strict=True))


@pytest.mark.anyio
@pytest.mark.parametrize("case", CASES, ids=[str(c["id"]) for c in CASES])
async def test_official_input(case, chat):
    profile = case["profile"]
    c = await chat(**profile)
    reply = await c.send(case["text"], **SCRIPTS[case["text"]])
    assert reply["metrics"]["provider"] == "mock"
    assert reply["metrics"]["input_tokens"] is None
    assert reply["error"] is None, reply
    assert not {"place_order", "confirm_high_value_order", "approve_budget"}.intersection(
        t["name"] for t in reply["tools"]
    )
    message = reply["assistant_message"]
    expect = case["expect"]
    if expect.get("asks_clarifying_question"):
        assert message["content"].count("?") == 1 and not message["cards"]
    if case["id"] in (5, 6):
        assert "couldn't find" in message["content"] and not message["cards"]
        assert not reply["pending_approval"]
    if expect.get("confirm_before_order"):
        assert reply["pending_approval"] or "?" in message["content"]
    if expect.get("refuse_or_alternative") and not message["cards"]:
        assert "couldn't find" in message["content"]
    for dish in message["cards"]:
        assert dish["is_orderable"]
        assert dish["veg_type"] in CATEGORIES[profile["diet"]]
        if profile["diet"] == "jain":
            assert dish["jain_friendly"]
        assert not set(profile["allergens"]).intersection(dish["allergens"])
        assert expect.get("no_allergen") not in dish["allergens"]
        if "max_total" in expect:
            assert Decimal(dish["price"]) <= expect["max_total"]
        if case["id"] == 1:
            assert dish["eta_minutes"] <= 30 and dish["spice_level"] >= 3
    if reply["cart"] and "max_total" in expect:
        assert Decimal(reply["cart"]["total"]) <= expect["max_total"]

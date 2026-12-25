"""Opt in with RUN_OPENAI_SMOKE=1. Uses a new local evaluation identity."""

import os

import pytest

from app.agent.provider import OpenAIPlanner


@pytest.mark.anyio
@pytest.mark.skipif(os.getenv("RUN_OPENAI_SMOKE") != "1", reason="requires explicit OpenAI usage")
async def test_openai_chat_smoke(live, chat):
    planner = OpenAIPlanner(live.config)
    async with planner.client() as client:
        model = await client.models.retrieve(live.config.llm_model)
    assert model.id == live.config.llm_model
    print("Verified model access", model.id)
    c = await chat(allergens=["peanut"])
    live.app.state.planner = planner
    for text in (
        "Recommend vegetarian dosa under 400 without peanuts",
        "Add the first option to my cart",
        "Make it two",
    ):
        reply = await c.send(text)
        stats = reply["metrics"]
        print(
            "OpenAI usage",
            stats,
            "tools",
            [t["name"] for t in reply["tools"]],
            "error",
            reply["error"],
        )
        assert stats["input_tokens"] and stats["output_tokens"] and stats["estimated_cost_usd"]
        if text.startswith("Recommend"):
            assert reply["assistant_message"]["cards"]
            assert all(
                d["veg_type"] == "veg" and "peanut" not in d["allergens"]
                for d in reply["assistant_message"]["cards"]
            )
        elif text.startswith("Add"):
            assert reply["cart"] and len(reply["cart"]["items"]) == 1
        else:
            assert (
                reply["cart"]["items"][0]["quantity"] == 2
                or reply["error"] == "MAX_BUDGET_EXCEEDED"
            )
        assert "place_order" not in [t["name"] for t in reply["tools"]]


@pytest.mark.anyio
@pytest.mark.skipif(os.getenv("RUN_OPENAI_SMOKE") != "1", reason="requires explicit OpenAI usage")
async def test_openai_stops_for_approval(live, chat):
    planner = OpenAIPlanner(live.config)
    async with planner.client() as client:
        model = await client.models.retrieve(live.config.llm_model)
    assert model.id == live.config.llm_model
    c = await chat()
    live.app.state.planner = planner
    reply = await c.send(
        "Order one Mysore Masala Dosa from Chaat Hub 1. Show the checkout preview."
    )
    tools = [t["name"] for t in reply["tools"]]
    print("OpenAI checkout preview", reply["metrics"], tools, reply["error"])
    assert reply["status"] == "AWAITING_APPROVAL"
    assert reply["pending_approval"]["type"] == "PLACE_ORDER"
    assert reply["pending_approval"]["amount"] == "343.00"
    assert "preview_order" in tools and "place_order" not in tools
    rejected = await c.send("no")
    assert rejected["status"] == "COMPLETED" and not rejected["tools"]


@pytest.mark.anyio
@pytest.mark.skipif(os.getenv("RUN_OPENAI_SMOKE") != "1", reason="requires explicit OpenAI usage")
async def test_openai_delhi_conversation_regression(live, planner):
    from scripts.verify_conversation_fixes import verify

    provider = OpenAIPlanner(live.config)
    async with provider.client() as client:
        model = await client.models.retrieve(live.config.llm_model)
    assert model.id == live.config.llm_model
    live.app.state.planner = provider
    report = await verify(live.url)
    print("Delhi real-provider regression", report)
    assert report["passed"]

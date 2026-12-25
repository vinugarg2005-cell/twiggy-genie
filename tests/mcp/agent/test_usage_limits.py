import asyncio

import pytest

pytestmark = pytest.mark.anyio


@pytest.fixture
def limited(live, monkeypatch):
    for key, value in {
        "llm_limits_enabled": True,
        "llm_user_per_minute": 1,
        "llm_user_per_day": 100,
        "llm_global_per_day": 1000,
        "llm_max_concurrent": 8,
    }.items():
        monkeypatch.setattr(live.config, key, value)


async def test_limit_blocks_model_but_allows_replay_and_approval(chat, limited):
    c = await chat()
    from uuid import uuid4

    key = str(uuid4())
    c.planner.plans["order dosa"] = {
        "intent": "order",
        "dish": "Mysore Masala Dosa",
        "restaurant": "Chaat Hub 1",
    }
    first = await c.post("order dosa", key=key)
    pending = first.json()["pending_approval"]
    assert pending
    assert (await c.post("order dosa", key=key)).json() == first.json()
    blocked = await c.post("another request")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "LLM_RATE_LIMIT"
    rejected = await c.decide(pending, "reject")
    assert rejected.status_code == 200 and not rejected.json()["pending_approval"]


async def test_user_limit_spans_conversations_but_not_users(chat, http, limited):
    c = await chat()
    await c.send("show dosa", intent="recommend", dish="dosa")
    new = (await http.post("/api/chat/conversations", headers=c.headers)).json()
    c.url = "/api/chat/conversations/" + new["conversation_id"]
    assert (await c.post("show dosa")).status_code == 429
    other = await chat()
    assert (await other.send("show dosa", intent="recommend", dish="dosa"))["assistant_message"][
        "cards"
    ]


async def test_global_limit_serializes_independent_users(chat, live, limited, monkeypatch):
    from sqlalchemy import text

    with live.engine.connect() as db:
        count = db.scalar(text("SELECT count(*) FROM llm_admissions"))
    monkeypatch.setattr(live.config, "llm_global_per_day", count + 1)
    a, b = await chat(), await chat()
    a.planner.plans["food"] = {"intent": "clarify"}
    replies = await asyncio.gather(a.post("food"), b.post("food"))
    assert sorted(r.status_code for r in replies) == [200, 429]


async def test_readiness(live, http):
    assert (await http.get("/ready")).status_code == 200


async def test_deployment_verifier(live):
    from scripts.verify_deployment import verify

    await verify(live.url)

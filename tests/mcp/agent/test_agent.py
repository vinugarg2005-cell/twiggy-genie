import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio


async def test_interrupt_and_resume(chat, live, planner):
    c = await chat()
    first = await c.order()
    assert first["status"] == "AWAITING_APPROVAL", first
    pending = first["pending_approval"]
    assert pending["type"] == "PLACE_ORDER"
    with live.engine.connect() as db:
        assert db.scalar(text("select count(*) from checkpoints")) > 0
    # The next HTTP request builds a fresh graph and client from persistent state.
    reply = await c.send("yes")
    assert reply["status"] == "COMPLETED", reply
    assert reply["assistant_message"]["cards"][0]["status"] == "PLACED"
    assert len(planner.contexts) == 1
    assert (await c.decide(pending)).status_code == 409
    assert (await c.send("yes"))["error"] == "NO_APPROVAL"
    tracked = await c.send("track it", intent="track")
    assert tracked["assistant_message"]["cards"][0]["status"] == "PLACED"
    cancel = await c.send("cancel it", intent="cancel")
    assert cancel["pending_approval"]["type"] == "CANCEL_ORDER"
    assert (await c.decide(cancel["pending_approval"])).json()["assistant_message"]["cards"][0][
        "status"
    ] == "CANCELLED"


async def test_budget_then_two_consents(chat):
    c = await chat(budget=200)
    budget = await c.order(7)
    assert budget["pending_approval"]["type"] == "BUDGET_OVERRIDE", budget
    assert budget["cart"]["items"] == []
    first = await c.send("Yes!")
    assert first["pending_approval"]["type"] == "PLACE_ORDER", first
    key = str(uuid4())
    second = (await c.decide(first["pending_approval"], key=key)).json()
    assert second["pending_approval"]["type"] == "HIGH_VALUE_ORDER", second
    assert (await c.decide(first["pending_approval"], key=key)).json() == second
    assert (await c.decide(first["pending_approval"])).status_code == 409
    final = await c.send("yes")
    assert final["assistant_message"]["cards"][0]["total"] == "2401.00", final


async def test_ownership_and_concurrent_approval(chat, http):
    a, b = await asyncio.gather(chat(), chat())
    first = await a.order()
    pending = first["pending_approval"]
    assert (await b.decide(pending)).status_code == 404
    for suffix in ["", "/messages"]:
        assert (await http.get(a.url + suffix, headers=b.headers)).status_code == 404
    assert (await http.get(a.url)).status_code == 401
    results = await asyncio.gather(a.decide(pending), a.decide(pending))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (await b.send("cart", intent="cart"))["cart"]["items"] == []

import asyncio
from threading import Barrier
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.mcp_server.server import TOOLS
from app.models import Order, OrderConfirmation
from scripts.verify_mcp import connect

pytestmark = pytest.mark.anyio


async def test_overlapping_authenticated_requests(live, issue, monkeypatch):
    left, right = await asyncio.gather(issue(diet="jain"), issue(diet="nonveg"))
    # Hold both requests inside the worker pool so this exercises real overlap.
    barrier = Barrier(2, timeout=5)
    tool = TOOLS["add_to_cart"]
    original = tool.handler

    def overlap(ctx, args):
        barrier.wait()
        return original(ctx, args)

    monkeypatch.setattr(tool, "handler", overlap)
    async with connect(live.url, left) as a, connect(live.url, right) as b:
        await asyncio.gather(a.list_tools(), b.list_tools())
        for quantity in range(1, 4):
            added = await asyncio.gather(
                a.call_tool("add_to_cart", {"dish_id": "D0005"}),
                b.call_tool("add_to_cart", {"dish_id": "D0002"}),
            )
            carts = await asyncio.gather(a.call_tool("view_cart", {}), b.call_tool("view_cart", {}))
            assert carts[0].structured_content["cart_id"] != carts[1].structured_content["cart_id"]
            for index, dish_id in enumerate(["D0005", "D0002"]):
                data = carts[index].structured_content
                assert data == added[index].structured_content
                assert len(data["items"]) == 1
                assert data["items"][0]["dish_id"] == dish_id
                assert data["items"][0]["quantity"] == quantity
                assert left not in str(data) and right not in str(data)


@pytest.mark.parametrize("high", [False, True])
async def test_two_clients_cannot_duplicate_order(live, issue, high):
    token = await issue()
    async with connect(live.url, token) as a, connect(live.url, token) as b:
        await asyncio.gather(a.list_tools(), b.list_tools())
        await a.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 6 if high else 1})
        cid = (await a.call_tool("preview_order", {})).structured_content["confirmation_id"]
        args = {"confirmation_id": cid}
        name = "place_order"
        if high:
            pending = await a.call_tool(name, args)
            assert pending.structured_content["order_placed"] is False
            name = "confirm_high_value_order"
        results = await asyncio.gather(a.call_tool(name, args), b.call_tool(name, args))
        assert sum(r.is_error for r in results) == 1
        failed = next(r for r in results if r.is_error)
        assert failed.structured_content["error"]["code"] == "CONFIRMATION_CONSUMED"
        with live.engine.connect() as db:
            user = db.scalar(
                select(OrderConfirmation.user_id).where(OrderConfirmation.id == UUID(cid))
            )
            assert (
                db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user)) == 1
            )


async def test_failed_call_rolls_back_without_exposing_internals(live, issue, monkeypatch):
    token = await issue()
    tool = TOOLS["add_to_cart"]
    original = tool.handler

    def fail_after_flush(ctx, args):
        original(ctx, args)
        raise RuntimeError("private test diagnostic")

    monkeypatch.setattr(tool, "handler", fail_after_flush)
    async with connect(live.url, token) as session:
        failed = await session.call_tool("add_to_cart", {"dish_id": "D0001"})
        assert failed.is_error and failed.structured_content["error"]["code"] == "INTERNAL_ERROR"
        assert "private test diagnostic" not in failed.model_dump_json()
        assert not (await session.call_tool("view_cart", {})).structured_content["items"]

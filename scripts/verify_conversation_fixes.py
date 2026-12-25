"""Real-provider Delhi conversation check using fresh users; creates no orders."""

import argparse
import asyncio
import json
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2


async def verify(base):
    url = urlsplit(base)
    if url.scheme != "https" and not (
        url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
    ):
        raise ValueError("HTTPS required outside loopback")
    results = []
    async with httpx2.AsyncClient(base_url=base, timeout=120, follow_redirects=False) as http:

        async def identity():
            response = await http.post(
                "/api/eval/token", json={"city": "Delhi", "diet": "veg", "allergens": []}
            )
            http.headers["Authorization"] = (
                "Bearer " + response.raise_for_status().json()["access_token"]
            )
            conversation = (await http.post("/api/chat/conversations", json={})).raise_for_status()
            return "/api/chat/conversations/" + conversation.json()["conversation_id"]

        async def send(path, message, expected_error=None):
            response = await http.post(
                path + "/messages", json={"message": message, "client_message_id": str(uuid4())}
            )
            reply = response.raise_for_status().json()
            assert reply["error"] == expected_error, reply["error"]
            assert reply["metrics"]["provider"] == "openai"
            assert reply["metrics"]["input_tokens"] and reply["metrics"]["output_tokens"]
            assert not reply["pending_approval"]
            assert "place_order" not in {t["name"] for t in reply["tools"]}
            results.append(
                {
                    "message": message,
                    "expected_error": expected_error,
                    "metrics": reply["metrics"],
                    "tools": reply["tools"],
                }
            )
            return reply

        path = await identity()
        added = await send(path, "Add one Chilli Paneer from Royal Point 3 under ₹300.")
        before = added["cart"]
        assert before["total"] == "184.00" and len(before["items"]) == 1
        blocked = await send(path, "Make it two.", "MAX_BUDGET_EXCEEDED")
        assert all(amount in blocked["assistant_message"]["content"] for amount in ("368", "300"))
        assert (await http.get("/api/cart")).raise_for_status().json() == before
        replaced = await send(path, "Swap it for something less spicy.")
        after = replaced["cart"]
        assert after and after["revision"] == before["revision"] + 1
        assert after["restaurant_id"] == before["restaurant_id"]
        assert after["items"][0]["dish_id"] != before["items"][0]["dish_id"]
        dish = (
            (await http.get("/api/dishes/" + after["items"][0]["dish_id"]))
            .raise_for_status()
            .json()
        )
        assert dish["spice_level"] < 3 and dish["veg_type"] == "veg"
        assert Decimal(after["total"]) <= 300
        fastest = await send(path, "Which vegetarian dishes have the shortest delivery time?")
        cards = fastest["assistant_message"]["cards"]
        assert cards and all("dish_id" in d and d["is_orderable"] for d in cards)
        assert [d["eta_minutes"] for d in cards] == sorted(d["eta_minutes"] for d in cards)
        safe = await send(path, "Show dishes without dairy or peanuts.")
        cards = safe["assistant_message"]["cards"]
        assert cards and all(
            "dish_id" in d
            and d["veg_type"] == "veg"
            and not {"dairy", "peanut"}.intersection(d["allergens"])
            and Decimal(d["price"]) <= 300
            for d in cards
        )
        assert (await http.get("/api/orders")).raise_for_status().json() == []
        # A separate user has no inherited cart or conversation maximum.
        path = await identity()
        await send(path, "Add one Chilli Paneer from Royal Point 3.")
        doubled = await send(path, "Make it two.")
        assert doubled["cart"]["items"][0]["quantity"] == 2
        assert doubled["cart"]["total"] == "368.00"
        assert (await http.get("/api/orders")).raise_for_status().json() == []
    return {
        "base_url": base,
        "passed": True,
        "fresh_users": 2,
        "orders_created": 0,
        "turns": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(verify(args.base_url.rstrip("/"))), indent=2))

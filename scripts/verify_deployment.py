"""Exercise all eight tools against a fresh evaluation identity and simulated order."""

import argparse
import asyncio
from urllib.parse import urlsplit

import httpx2

from scripts.verify_mcp import MANDATORY, connect


async def verify(base):
    url = urlsplit(base)
    if url.scheme != "https" and not (
        url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost"}
    ):
        raise ValueError("HTTPS required outside loopback")
    async with httpx2.AsyncClient(base_url=base, follow_redirects=False) as http:
        assert (await http.get("/ready")).status_code == 200

        async def identity():
            response = await http.post(
                "/api/eval/token",
                json={
                    "city": "Bengaluru",
                    "diet": "veg",
                    "allergens": ["peanut"],
                    "budget": 500,
                },
            )
            response.raise_for_status()
            return response.json()["access_token"]

        async with (
            connect(base, await identity()) as owner,
            connect(base, await identity()) as other,
        ):
            assert MANDATORY <= {t.name for t in (await owner.list_tools()).tools}
            called = set()

            async def call(name, **args):
                response = await owner.call_tool(name, args)
                assert not response.is_error, name
                called.add(name)
                return response.structured_content

            restaurants = await call(
                "search_restaurants", city="Bengaluru", dish_name="Mysore Masala Dosa"
            )
            assert restaurants["items"]
            menu = await call(
                "get_menu",
                restaurant_id=restaurants["items"][0]["restaurant_id"],
                dish_name="Mysore Masala Dosa",
            )
            dish = next(d for d in menu["items"] if d["is_orderable"] and float(d["price"]) <= 500)
            cart = await call("add_to_cart", dish_id=dish["dish_id"], quantity=1)
            assert (await call("view_cart"))["items"] == cart["items"]
            isolated = (await other.call_tool("view_cart", {})).structured_content
            assert not isolated["items"]
            preview = await call("preview_order", cart_revision=cart["revision"])
            # Executing this verifier explicitly authorizes its one simulated order.
            order = await call("place_order", confirmation_id=preview["confirmation_id"])
            duplicate = await owner.call_tool(
                "place_order", {"confirmation_id": preview["confirmation_id"]}
            )
            assert duplicate.is_error
            tracked = await call("track_order", order_id=order["order_id"])
            assert tracked["order_id"] == order["order_id"]
            hidden = await other.call_tool("track_order", {"order_id": order["order_id"]})
            assert hidden.is_error
            cancelled = await call("cancel_order", order_id=order["order_id"])
            assert cancelled["status"] == "CANCELLED"
            assert (await call("track_order", order_id=order["order_id"]))["status"] == "CANCELLED"
            assert called == MANDATORY
            print(
                "All eight tools passed over exact /mcp. Duplicate placement and cross-user access rejected. Simulated order cancelled."
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()
    asyncio.run(verify(args.base_url.rstrip("/")))

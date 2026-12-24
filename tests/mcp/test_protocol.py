import json

import pytest

from scripts.verify_mcp import MANDATORY, connect, verify

pytestmark = pytest.mark.anyio


async def test_verifier(live):
    await verify(live.url)


async def test_tool_contracts(live, issue):
    token = await issue()
    async with connect(live.url, token) as session:
        tools = {t.name: t for t in (await session.list_tools()).tools}
        assert set(tools) == MANDATORY | {
            "update_cart_item",
            "replace_cart_item",
            "remove_from_cart",
            "approve_budget",
            "confirm_high_value_order",
        }
        for tool in tools.values():
            assert tool.description and tool.output_schema["type"] == "object"
            assert tool.input_schema["additionalProperties"] is False
            assert "user_id" not in json.dumps(tool.input_schema)
            assert token not in tool.model_dump_json()
        for name in ["search_restaurants", "get_menu"]:
            assert {"min_spice", "max_spice"} <= set(tools[name].input_schema["properties"])
        for name in ["place_order", "confirm_high_value_order"]:
            assert list(tools[name].input_schema["properties"]) == ["confirmation_id"]
            assert tools[name].input_schema["required"] == ["confirmation_id"]
            assert tools[name].annotations.destructive_hint
        for name, args in [
            ("view_cart", {"user_id": "another"}),
            ("add_to_cart", {"dish_id": "D0001", "quantity": 0}),
            ("get_menu", {"restaurant_id": "R001", "min_spice": 4, "max_spice": 1}),
            ("search_restaurants", {"max_spice": 6}),
            ("place_order", {}),
            ("place_order", {"confirmation_id": token}),
            ("view_cart", {"token": token}),
        ]:
            result = await session.call_tool(name, args)
            assert (
                result.is_error
                and result.structured_content["error"]["code"] == "INVALID_ARGUMENTS"
            )
            assert token not in result.model_dump_json()
        assert not (await session.call_tool("view_cart", {})).structured_content["items"]

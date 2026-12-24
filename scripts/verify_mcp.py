"""Verify Streamable HTTP with the official client. No checkout or token output."""

import argparse
import asyncio
import json
import subprocess
import tempfile
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2
from mcp.client import ClientSession
from mcp.client.streamable_http import streamable_http_client

MANDATORY = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def reject_redirect(response):
    if 300 <= response.status_code < 400:
        raise RuntimeError("The MCP endpoint must work without redirects")


@asynccontextmanager
async def connect(base, token):
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            follow_redirects=False,
            event_hooks={"response": [reject_redirect]},
            timeout=15,
        ) as http,
        streamable_http_client(base + "/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


def check_inspector(executable, base, token):
    # Avoid putting the bearer in process arguments, persistent catalogs or console output.
    entry = {
        "type": "streamable-http",
        "url": base + "/mcp",
        "requestInit": {"headers": {"Authorization": f"Bearer {token}"}},
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json") as config:
        json.dump({"mcpServers": {"twiggy": entry}}, config)
        config.flush()
        for method, extra in [("tools/list", []), ("tools/call", ["--tool-name", "view_cart"])]:
            run = subprocess.run(
                [
                    executable,
                    "--cli",
                    "--config",
                    config.name,
                    "--server",
                    "twiggy",
                    "--method",
                    method,
                    "--quiet",
                    "--format",
                    "json",
                    *extra,
                ],
                check=False,
                capture_output=True,
                timeout=30,
            )
            if run.returncode:
                raise RuntimeError(f"Inspector {method} failed with exit code {run.returncode}")
            envelope = json.loads(run.stdout)
            data = envelope.get("result", envelope)
            if method == "tools/list":
                if not MANDATORY.issubset(t["name"] for t in data["tools"]):
                    raise RuntimeError("Inspector did not find all mandatory tools")
            elif data.get("isError") or "cart_id" not in data.get("structuredContent", {}):
                raise RuntimeError("Inspector view_cart failed")
            print(f"Inspector {method} passed")


async def verify(base, inspector=None):
    url = urlsplit(base)
    if url.scheme != "https" and not (
        url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"}
    ):
        raise ValueError("Use HTTPS outside loopback")
    async with httpx2.AsyncClient(follow_redirects=False) as http:
        response = await http.post(
            base + "/api/eval/token",
            json={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500},
        )
        response.raise_for_status()
        token = response.json()["access_token"]
    async with connect(base, token) as session:
        tools = (await session.list_tools()).tools
        missing = MANDATORY - {t.name for t in tools}
        if missing:
            raise RuntimeError(f"Missing mandatory tools: {sorted(missing)}")
        print(
            f"Authenticated at /mcp. Found {len(tools)} tools including all eight required tools."
        )
        for name, args in [
            ("search_restaurants", {"city": "Bengaluru"}),
            ("get_menu", {"restaurant_id": "R001", "min_spice": 0, "max_spice": 4}),
            ("view_cart", {}),
        ]:
            response = await session.call_tool(name, args)
            if response.is_error or not response.structured_content:
                raise RuntimeError(f"{name} failed")
            if name != "view_cart" and not response.structured_content["items"]:
                raise RuntimeError("Empty catalog. Check dataset ingestion.")
            print(f"{name} passed")
    if inspector:
        await asyncio.to_thread(check_inspector, inspector, base, token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--inspector", help="Optional path to the MCP Inspector executable")
    args = parser.parse_args()
    asyncio.run(verify(args.base_url.rstrip("/"), args.inspector))

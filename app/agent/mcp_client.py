"""Per-run authenticated transport. Only validated results leave this boundary."""

import asyncio
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

import httpx2
from mcp.client import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.mcp_server.server import TOOLS
from app.schemas.chat import Trace

READS = {"search_restaurants", "get_menu", "view_cart", "track_order"}
EDITS = {"add_to_cart", "remove_from_cart", "replace_cart_item", "update_cart_item"}
SENSITIVE = {"approve_budget", "place_order", "confirm_high_value_order", "cancel_order"}
ALLOWED = READS | EDITS | SENSITIVE | {"preview_order"}
VIOLATIONS = {
    "ALLERGEN_CONFLICT",
    "DIET_CONFLICT",
    "MAX_BUDGET_EXCEEDED",
    "SPICE_LIMIT",
    "ETA_LIMIT",
    "RESTAURANT_CLOSED",
    "CITY_MISMATCH",
}


class ToolError(Exception):
    def __init__(self, code, details=None):
        self.code = code
        self.details = details or {}


async def reject_redirect(response):
    if 300 <= response.status_code < 400:
        raise RuntimeError("MCP redirects disabled")


@asynccontextmanager
async def connect(settings, token):
    timeout = settings.agent_mcp_timeout_seconds
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            follow_redirects=False,
            event_hooks={"response": [reject_redirect]},
            trust_env=False,
            timeout=timeout,
        ) as http,
        streamable_http_client(settings.mcp_server_url, http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        async with asyncio.timeout(timeout):
            await client.initialize()
            tools = (await client.list_tools()).tools
            names = {
                t.name
                for t in tools
                if t.name in ALLOWED
                and t.input_schema == TOOLS[t.name].schema.input_schema
                and t.output_schema == TOOLS[t.name].schema.output_schema
            }
        yield client, names


async def invoke(ctx, name, args, *, approved=False):
    if name not in ctx.names or (not approved and (name in SENSITIVE or "budget_approval" in args)):
        raise ToolError("ACTION_BLOCKED")
    if ctx.metrics.tool_calls >= ctx.settings.agent_max_tool_calls:
        raise ToolError("TOOL_LIMIT")
    payload = TOOLS[name].inputs.model_validate(args).model_dump(mode="json", exclude_none=True)
    call_id = uuid4()
    await ctx.db.execute(
        "INSERT INTO agent_tool_calls(id,run_id,name,status) VALUES(%s,%s,%s,'STARTED')",
        (call_id, ctx.run_id, name),
    )
    ctx.metrics.tool_calls += 1
    ctx.emit("tool.started", {"name": name})
    started = monotonic()
    status = "UNAVAILABLE"
    ctx.writing = name not in READS
    try:
        async with asyncio.timeout(ctx.settings.agent_mcp_timeout_seconds):
            try:
                result = await ctx.client.call_tool(name, payload)
            except Exception:  # noqa: BLE001 - discard transport exception details before checkpointing
                raise ToolError("MCP_UNAVAILABLE") from None
        data = result.structured_content
        if result.is_error:
            error = data["error"]
            code = error["code"]
            if not code.isidentifier() or len(code) > 64:
                raise ValueError("Malformed tool error")
            status = code
            ctx.writing = False
            if code in VIOLATIONS:
                ctx.metrics.constraint_violations.append(code)
            raise ToolError(code, error.get("details"))
        value = TOOLS[name].outputs.validate_python(data).model_dump(mode="json")
        ctx.writing = False
        status = "OK"
        return value
    finally:
        latency = int((monotonic() - started) * 1000)
        trace = Trace(name=name, status=status, latency_ms=latency)
        ctx.traces.append(trace)
        ctx.emit("tool.completed", trace.model_dump())
        await ctx.db.execute(
            "UPDATE agent_tool_calls SET status=%s,latency_ms=%s WHERE id=%s",
            (status, latency, call_id),
        )

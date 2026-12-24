"""Expose the commerce services through the official stateless MCP transport."""

import logging
from contextlib import asynccontextmanager
from typing import get_type_hints

from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import CommerceError
from app.db.session import get_engine
from app.mcp_server.auth import BearerTransport
from app.mcp_server.context import CommerceContext, subject
from app.mcp_server.errors import failure, result
from app.mcp_server.tools import cart, discovery, orders
from app.models import User

logger = logging.getLogger(__name__)


class Tool:
    """Generate the wire contract from the same types used to validate each call."""

    def __init__(self, handler, *, read_only=False, destructive=False):
        self.handler = handler
        hints = get_type_hints(handler)
        self.inputs = hints["args"]
        self.outputs = TypeAdapter(hints["return"])
        self.schema = types.Tool(
            name=handler.__name__,
            description=handler.__doc__,
            inputSchema=self.inputs.model_json_schema(),
            outputSchema={"type": "object", **self.outputs.json_schema(mode="serialization")},
            annotations=types.ToolAnnotations(
                readOnlyHint=read_only,
                destructiveHint=destructive,
                idempotentHint=read_only,
                openWorldHint=False,
            ),
        )


TOOLS = {
    t.schema.name: t
    for t in (
        Tool(discovery.search_restaurants, read_only=True),
        Tool(discovery.get_menu, read_only=True),
        Tool(cart.add_to_cart, destructive=True),
        Tool(cart.view_cart, read_only=True),
        Tool(orders.preview_order),
        Tool(orders.place_order, destructive=True),
        Tool(orders.track_order, read_only=True),
        Tool(orders.cancel_order, destructive=True),
        Tool(cart.update_cart_item, destructive=True),
        Tool(cart.remove_from_cart, destructive=True),
        Tool(cart.replace_cart_item, destructive=True),
        Tool(cart.approve_budget, destructive=True),
        Tool(orders.confirm_high_value_order, destructive=True),
    )
}


async def list_tools(ctx, params):
    return types.ListToolsResult(tools=[tool.schema for tool in TOOLS.values()])


class CommerceMCP:
    def __init__(self, settings, engine=None):
        self.settings = settings
        self.engine = engine
        self.server = Server(
            "twiggy-genie", version="0.3.0", on_list_tools=list_tools, on_call_tool=self.call_tool
        )
        self.endpoint = BearerTransport(self.handle_request, self.session, settings)

    def session(self):
        return Session(self.engine or get_engine(), expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(self, app):
        self.manager = StreamableHTTPSessionManager(
            self.server,
            stateless=True,
            json_response=True,
            security_settings=TransportSecuritySettings(
                allowed_hosts=self.settings.mcp_allowed_hosts,
                allowed_origins=self.settings.mcp_allowed_origins,
            ),
        )
        async with self.manager.run():
            yield

    async def handle_request(self, scope, receive, send):
        await self.manager.handle_request(scope, receive, send)

    async def call_tool(self, ctx, params):
        tool = TOOLS.get(params.name)
        if tool is None:
            return failure("UNKNOWN_TOOL", "Unknown tool")
        try:
            args = tool.inputs.model_validate(params.arguments or {})
        except ValidationError as exc:
            # Do not echo arguments or unknown property names in validation failures.
            fields = sorted(
                {
                    str(e["loc"][0])
                    for e in exc.errors()
                    if e["loc"] and e["loc"][0] in tool.inputs.model_fields
                }
            )
            return failure("INVALID_ARGUMENTS", "Check the tool input schema", {"fields": fields})
        try:
            return await run_in_threadpool(self.execute, subject.get(), tool, args)
        except CommerceError as exc:
            return failure(exc.code, str(exc), exc.details)
        except Exception as exc:  # noqa: BLE001 - redact unexpected errors at the protocol boundary
            logger.error("MCP %s failed (%s)", tool.schema.name, type(exc).__name__)
            return failure("INTERNAL_ERROR", "Tool execution failed")

    def execute(self, user_id, tool, args):
        # Complete the transaction on one thread and validate output before commit.
        with self.session() as db, db.begin():
            user = db.get(User, user_id)
            if not user or (user.is_eval and not self.settings.eval_enabled):
                return failure("UNAUTHORIZED", "Account unavailable")
            value = tool.handler(CommerceContext(db, user, self.settings), args)
            validated = tool.outputs.validate_python(value.model_dump())
            return result(validated.model_dump(mode="json"))

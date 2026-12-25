"""Serialize a single conversation across processes without a transaction across network IO."""

import asyncio
import hashlib
import logging
from decimal import Decimal, InvalidOperation
from time import monotonic
from uuid import uuid4

from langgraph.types import Command
from langsmith import tracing_context
from psycopg.types.json import Jsonb

from app.agent.checkpoints import connection
from app.agent.graph import build
from app.agent.mcp_client import VIOLATIONS, ToolError, connect
from app.core.exceptions import CommerceError
from app.schemas.chat import Decision, MessageView, Metrics, Reply
from app.services.usage_limits import admit

logger = logging.getLogger(__name__)


# Exact human input only. Never call this on an assistant turn or a model/tool output.
def human_decision(text):
    normalized = text.strip().casefold().rstrip(".!").strip()
    if normalized in {"yes", "yes please", "approve", "confirm", "i approve", "i confirm"}:
        return "approve"
    if normalized in {"no", "no thanks", "reject", "decline", "do not proceed"}:
        return "reject"
    return None


class Run:
    draft = claim = pending = cart = decision = None
    writing = False
    phase = "MCP_UNAVAILABLE"

    def __init__(self, db, cid, settings, provider, profile, version, emit):
        self.db = db
        self.cid = cid
        self.settings = settings
        self.provider = provider
        self.profile = profile
        self.profile_version = version
        self.emit = emit
        self.run_id = uuid4()
        self.traces = []
        self.metrics = Metrics(
            provider=provider.name,
            model=settings.llm_model if provider.name == "openai" else provider.name,
        )


async def one(db, sql, *params):
    return await (await db.execute(sql, params)).fetchone()


async def save_message(ctx, role, text, cards):
    row = await one(
        ctx.db,
        """INSERT INTO conversation_messages
        (id,conversation_id,role,content,cards) VALUES (%s,%s,%s,%s,%s) RETURNING *""",
        uuid4(),
        ctx.cid,
        role,
        text,
        Jsonb(cards),
    )
    return MessageView.model_validate(row)


def explain(code, details=None):
    if code == "MAX_BUDGET_EXCEEDED":
        message = "This request exceeds your explicit maximum budget."
        try:
            total, maximum = (Decimal(str((details or {})[k])) for k in ("total", "max_budget"))
            if all(v.is_finite() and 0 < v < Decimal("1e12") for v in (total, maximum)):
                message = (
                    f"The proposed cart total of ₹{total:.2f} exceeds "
                    f"your explicit maximum budget of ₹{maximum:.2f}."
                )
        except (KeyError, TypeError, ValueError, InvalidOperation):
            # Tool error text is untrusted. Only bounded, parsed numbers may be shown.
            pass
        return message + " Reduce the quantity or deliberately change your request budget."
    if code in VIOLATIONS or code == "REQUEST_CONFLICT":
        return "That choice conflicts with your restrictions or availability. Would you like another option?"
    if code in {
        "APPROVAL_EXPIRED",
        "CONFIRMATION_EXPIRED",
        "STALE_APPROVAL",
        "STALE_CART",
        "STALE_CONFIRMATION",
        "APPROVAL_MISMATCH",
        "CONFIRMATION_CONSUMED",
    }:
        return "That approval is no longer valid. Please review the current details and request a fresh preview."
    return {
        "INVALID_PLAN": "I couldn't safely interpret that. Which dish or action did you mean?",
        "PROVIDER_UNAVAILABLE": "I couldn't reach the language model. Please try again later.",
        "NOT_FOUND": "I couldn't find that item or order in your account.",
        "CANCELLATION_CLOSED": "This order can no longer be cancelled.",
        "RESTAURANT_CONFLICT": "Your cart already contains food from another restaurant.",
        "NO_CHANGE": "Your cart already has that quantity.",
        "NO_APPROVAL": "There is no pending approval. What would you like to do?",
        "UNCERTAIN": "I couldn't verify the outcome. Check your cart and order history before taking another action.",
        "LOCATION_REQUIRED": "Which delivery city should be set on your profile?",
    }.get(code, "I couldn't complete that request. Please check your cart or order details.")


async def execute_graph(ctx, thread, token, text):
    config = {
        "configurable": {"thread_id": str(thread)},
        "recursion_limit": 12 + ctx.settings.agent_max_iterations,
    }
    graph = build(ctx.checkpoint_db)
    if ctx.decision:
        checkpoint = await graph.aget_state(config)
        if (
            not checkpoint.interrupts
            or checkpoint.values.get("pending") != ctx.decision["approval_id"]
        ):
            raise ToolError("STALE_APPROVAL")
        request = Command(resume=ctx.decision)
    else:
        history = await (
            await ctx.db.execute(
                """SELECT role,content FROM conversation_messages
            WHERE conversation_id=%s ORDER BY created_at DESC LIMIT 9""",
                (ctx.cid,),
            )
        ).fetchall()
        request = {
            "text": text,
            "history": history[1:][::-1],
            "answer": "",
            "cards": [],
            "pending": None,
        }
    async with connect(ctx.settings, token) as (ctx.client, ctx.names):
        return await graph.ainvoke(request, config=config, context=ctx, durability="sync")


async def process(ctx, thread, token, text):
    start = monotonic()
    error = None
    cards = []
    try:
        if not ctx.decision and human_decision(text):
            raise ToolError("NO_APPROVAL")
        with tracing_context(enabled=False):
            async with asyncio.timeout(ctx.settings.agent_run_timeout_seconds):
                state = await execute_graph(ctx, thread, token, text)
        answer = state["answer"]
        cards = state.get("cards", [])
    except Exception as exc:  # noqa: BLE001 - redact transport and provider exceptions
        # The SDK's async context managers can wrap domain exceptions in exception groups.
        cause = exc
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        error = cause.code if isinstance(cause, ToolError) else ctx.phase
        if isinstance(cause, TimeoutError):
            error = "AGENT_TIMEOUT"
        if ctx.writing:
            error = "UNCERTAIN"
        if error in VIOLATIONS and error not in ctx.metrics.constraint_violations:
            ctx.metrics.constraint_violations.append(error)
        logger.warning("Chat run %s failed (%s, %s)", ctx.run_id, error, type(cause).__name__)
        answer = explain(error, cause.details if isinstance(cause, ToolError) else None)
        ctx.pending = None
        await ctx.db.execute(
            """UPDATE agent_approvals SET status='INVALID'
             WHERE conversation_id=%s AND (status='PENDING' OR (decision_run=%s AND status='CLAIMED'))""",
            (ctx.cid, ctx.run_id),
        )
    ctx.metrics.latency_ms = int((monotonic() - start) * 1000)
    status = "AWAITING_APPROVAL" if ctx.pending else "COMPLETED"
    if error:
        status = "UNCERTAIN" if error == "UNCERTAIN" else "FAILED"
    async with ctx.db.transaction():
        message = await save_message(ctx, "assistant", answer, cards)
        reply = Reply(
            conversation_id=ctx.cid,
            run_id=ctx.run_id,
            status=status,
            assistant_message=message,
            pending_approval=ctx.pending,
            cart=ctx.cart,
            metrics=ctx.metrics,
            tools=ctx.traces,
            error=error,
        )
        await ctx.db.execute(
            "UPDATE agent_runs SET status=%s,metrics=%s,response=%s WHERE id=%s",
            (
                status,
                Jsonb(ctx.metrics.model_dump(mode="json")),
                Jsonb(reply.model_dump(mode="json")),
                ctx.run_id,
            ),
        )
    return reply


async def run_turn(url, cid, owner, settings, provider, token, body, approval_id, emit):
    async with connection(url) as db, connection(url) as checkpoint_db:
        row = await one(
            db,
            """SELECT c.thread_id,u.diet,u.allergens,u.city,u.default_budget,u.updated_at,
            pg_try_advisory_lock(hashtextextended(c.id::text, 414)) AS locked
            FROM conversations c JOIN users u ON c.user_id=u.id WHERE c.id=%s AND c.user_id=%s""",
            cid,
            owner,
        )
        if not row:
            raise CommerceError("CONVERSATION_NOT_FOUND", "Conversation not found", 404)
        if not row["locked"]:
            raise CommerceError("CONVERSATION_BUSY", "Another turn is running")
        profile = {k: row[k] for k in ("diet", "allergens", "city")}
        if row["default_budget"]:
            profile["default_budget"] = str(row["default_budget"])
        ctx = Run(db, cid, settings, provider, profile, row["updated_at"].isoformat(), emit)
        ctx.checkpoint_db = checkpoint_db
        button = isinstance(body, Decision)
        request_id = body.client_request_id if button else body.client_message_id
        fingerprint = hashlib.sha256(
            (str(approval_id if button else None) + body.model_dump_json()).encode()
        ).hexdigest()
        old = await one(
            db,
            "SELECT * FROM agent_runs WHERE conversation_id=%s AND request_id=%s",
            cid,
            request_id,
        )
        if old:
            if old["request_hash"] != fingerprint or not old["response"]:
                raise CommerceError("REQUEST_CONFLICT", "Request already registered")
            return Reply.model_validate(old["response"])
        text = body.decision if button else body.message
        key = settings.openai_api_key
        if token in text or (key and key.get_secret_value() and key.get_secret_value() in text):
            raise CommerceError("INVALID_MESSAGE", "Remove credentials", 422)
        pending = await one(
            db, "SELECT * FROM agent_approvals WHERE conversation_id=%s AND status='PENDING'", cid
        )
        decision = body.decision if button else human_decision(text)
        if button and (not pending or pending["id"] != approval_id):
            prior = await one(
                db,
                "SELECT status FROM agent_approvals WHERE id=%s AND conversation_id=%s",
                approval_id,
                cid,
            )
            if not prior:
                raise CommerceError("APPROVAL_NOT_FOUND", "Approval not found", 404)
            raise CommerceError("STALE_APPROVAL", "Approval no longer pending")
        if pending and decision:
            if approval_id != pending["id"]:
                raise CommerceError("STALE_APPROVAL", "Review the current approval")
            ctx.decision = {"decision": decision, "approval_id": str(pending["id"])}
        async with db.transaction():
            needs_model = not button and not decision
            if settings.llm_limits_enabled and needs_model:
                await admit(db, owner, settings)
            if pending and not decision:
                await db.execute(
                    "UPDATE agent_approvals SET status='SUPERSEDED' WHERE id=%s", (pending["id"],)
                )
            await db.execute(
                """INSERT INTO agent_runs
                (id,conversation_id,request_id,status,metrics,request_hash) VALUES(%s,%s,%s,'RUNNING','{}',%s)""",
                (ctx.run_id, cid, request_id, fingerprint),
            )
            await save_message(ctx, "user", text, [])
            if settings.llm_limits_enabled and needs_model:
                await db.execute(
                    "INSERT INTO llm_admissions (run_id,user_id) VALUES (%s,%s)",
                    (ctx.run_id, owner),
                )
        emit("run.started", {"run_id": str(ctx.run_id)})
        return await process(ctx, row["thread_id"], token, text)

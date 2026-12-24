"""A bounded planner and a separate, resumable server-authorized action path."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.agent.actions import cart_text, execute, prepare, preview, restrictions, show_cart
from app.agent.mcp_client import ToolError, invoke
from app.agent.provider import Plan
from app.schemas.chat import ApprovalView


class State(TypedDict, total=False):
    text: str
    history: list[dict]
    plan: dict
    rules: dict
    choices: list[dict]
    order_id: str
    answer: str
    cards: list[dict]
    pending: str | None
    decision: dict | None


async def plan(state, runtime):
    ctx = runtime.context
    ctx.phase = "PROVIDER_UNAVAILABLE"
    context = {
        "profile": ctx.profile,
        "history": state["history"],
        "constraints": state.get("rules", {}),
        "suggestions": [d["name"] for d in state.get("choices", [])],
        "message": state["text"],
    }
    start = monotonic()
    ctx.metrics.iterations += 1
    try:
        async with asyncio.timeout(ctx.settings.agent_llm_timeout_seconds):
            proposal = Plan.model_validate(await ctx.provider.plan(context, ctx.metrics))
        rules = restrictions(state.get("rules"), proposal, state["text"])
    except (ValidationError, ValueError):
        ctx.metrics.constraint_violations.append("INVALID_PLAN")
        raise ToolError("INVALID_PLAN") from None
    except TimeoutError:
        raise ToolError("AGENT_TIMEOUT") from None
    except Exception:  # noqa: BLE001 - never persist provider exception text in checkpoint writes
        raise ToolError("PROVIDER_UNAVAILABLE") from None
    finally:
        ctx.metrics.llm_latency_ms = int((monotonic() - start) * 1000)
    ctx.phase = "MCP_UNAVAILABLE"
    return {
        "plan": proposal.model_dump(),
        "rules": rules,
        "pending": None,
        "cards": [],
        "decision": None,
    }


async def act(state, runtime):
    ctx = runtime.context
    return await execute(ctx, state, Plan.model_validate(state["plan"]))


async def prepare_approval(state, runtime):
    ctx = runtime.context
    draft = ctx.draft
    expiry = datetime.now(UTC) + timedelta(seconds=ctx.settings.agent_approval_ttl_seconds)
    if draft["expiry"]:
        expiry = min(expiry, datetime.fromisoformat(draft["expiry"]))
    pending = ApprovalView(approval_id=uuid4(), expires_at=expiry, **draft["summary"])
    summary = pending.model_dump(mode="json")
    await ctx.db.execute(
        """INSERT INTO agent_approvals
        (id,conversation_id,status,expires_at,action,summary)
        VALUES (%s,%s,'PENDING',%s,%s,%s)""",
        (pending.approval_id, ctx.cid, expiry, Jsonb(draft["action"]), Jsonb(summary)),
    )
    ctx.pending = pending
    question = {
        "BUDGET_OVERRIDE": f"{pending.change or 'Current cart'}. This exceeds your default budget of ₹{ctx.profile.get('default_budget')}. Approve ₹{pending.amount}?",
        "PLACE_ORDER": f"Place this order for ₹{pending.amount}?",
        "HIGH_VALUE_ORDER": f"This order exceeds ₹2,000. Confirm ₹{pending.amount} a second time?",
        "CANCEL_ORDER": f"Cancel order {pending.order_id} for ₹{pending.amount}?",
    }[pending.type]
    if pending.type in {"PLACE_ORDER", "HIGH_VALUE_ORDER"}:
        lines = ", ".join(
            f"{line.quantity} × {line.name} at ₹{line.unit_price}" for line in pending.items
        )
        question = f"{lines}. {question}"
    return {"pending": str(pending.approval_id), "answer": question, "decision": None, "cards": []}


def wait_for_human(state):
    # This node restarts on resume. Never perform IO or an action here.
    return {"decision": interrupt({"approval_id": state["pending"]})}


async def validate_resume(state, runtime):
    ctx = runtime.context
    decision = state["decision"]
    if decision != ctx.decision or decision["approval_id"] != state["pending"]:
        raise ToolError("STALE_APPROVAL")
    approved = decision["decision"] == "approve"
    cursor = await ctx.db.execute(
        """UPDATE agent_approvals SET
        status=CASE WHEN expires_at<=clock_timestamp() THEN 'EXPIRED' ELSE %s END,
        decision_run=%s WHERE id=%s AND conversation_id=%s AND status='PENDING'
        RETURNING status,action,summary""",
        ("CLAIMED" if approved else "REJECTED", ctx.run_id, state["pending"], ctx.cid),
    )
    row = await cursor.fetchone()
    if not row:
        raise ToolError("STALE_APPROVAL")
    if row["status"] == "EXPIRED":
        raise ToolError("APPROVAL_EXPIRED")
    if not approved:
        return {"answer": "I declined the request. No further action was taken.", "pending": None}
    if row["action"]["profile_version"] != ctx.profile_version:
        raise ToolError("STALE_APPROVAL")
    ctx.claim = row
    return {"pending": None}


async def execute_approved(state, runtime):
    ctx = runtime.context
    # A new request cannot reuse a claimed operation, even after checkpoint replay.
    row = ctx.claim
    action = row["action"]
    summary = row["summary"]
    args = action["args"]
    tool = action["tool"]
    if summary["cart_revision"] is not None:
        cart = await invoke(ctx, "view_cart", {})
        if cart["revision"] != summary["cart_revision"]:
            raise ToolError("STALE_CART")
    if datetime.fromisoformat(summary["expires_at"]) <= datetime.now(UTC):
        raise ToolError("APPROVAL_EXPIRED")
    result = await invoke(ctx, tool, args, approved=True)
    await ctx.db.execute(
        "UPDATE agent_approvals SET status='USED' WHERE decision_run=%s", (ctx.run_id,)
    )
    if summary["type"] == "BUDGET_OVERRIDE":
        show_cart(ctx, result)
        if action["checkout"]:
            return await preview(ctx, result, state["rules"])
        return {"answer": cart_text(result)}
    if result["status"] == "HIGH_VALUE_CONFIRMATION_REQUIRED":
        if result["confirmation_id"] != args["confirmation_id"]:
            raise ToolError("STALE_CONFIRMATION")
        return prepare(
            ctx,
            "HIGH_VALUE_ORDER",
            "confirm_high_value_order",
            args,
            {**summary, **result, "revision": summary["cart_revision"]},
        )
    if tool != "cancel_order":
        # The placement is final even if refreshing the empty cart fails.
        ctx.cart = None
        try:
            show_cart(ctx, await invoke(ctx, "view_cart", {}))
        except Exception:  # noqa: BLE001 - preserve the confirmed order result
            logging.getLogger(__name__).warning("Order confirmed, cart refresh unavailable")
    return {
        "answer": f"Order {result['order_id']} is {result['status']}. Total ₹{result['total']}.",
        "cards": [result],
        "order_id": result["order_id"],
        "choices": [],
    }


def build(db):
    graph = StateGraph(State)
    for node in (plan, act, prepare_approval, wait_for_human, validate_resume, execute_approved):
        graph.add_node(node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "act")
    graph.add_edge("prepare_approval", "wait_for_human")
    graph.add_edge("wait_for_human", "validate_resume")

    def after_action(state, runtime):
        return "prepare_approval" if runtime.context.draft else END

    def after_validation(state, runtime):
        return "execute_approved" if runtime.context.claim else END

    graph.add_conditional_edges("act", after_action)
    graph.add_conditional_edges("validate_resume", after_validation)
    graph.add_conditional_edges("execute_approved", after_action)
    return graph.compile(checkpointer=AsyncPostgresSaver(db))

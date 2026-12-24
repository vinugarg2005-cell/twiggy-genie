import asyncio
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.agent.provider import OpenAIPlanner
from app.api.dependencies import Bearer, Config, CurrentUser, Database
from app.core.exceptions import CommerceError
from app.models.conversation import AgentApproval, Conversation, Message
from app.schemas.chat import ConversationView, Decision, MessageView, Reply, Send
from app.services.conversations import run_turn

router = APIRouter(prefix="/api/chat/conversations", tags=["Chat"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def owned(db, owner, cid):
    row = db.scalar(
        select(Conversation).where(Conversation.id == cid, Conversation.user_id == owner)
    )
    if row is None:
        raise CommerceError("CONVERSATION_NOT_FOUND", "Conversation not found", 404)
    return row


def view(db, row):
    pending = db.scalar(
        select(AgentApproval.summary).where(
            AgentApproval.conversation_id == row.id,
            AgentApproval.status == "PENDING",
            AgentApproval.expires_at > func.now(),
        )
    )
    return ConversationView(
        conversation_id=row.id, created_at=row.created_at, pending_approval=pending
    )


@router.post("", status_code=201)
def create(db: Database, user: CurrentUser) -> ConversationView:
    row = Conversation(user_id=user.id)
    db.add(row)
    db.commit()
    return view(db, row)


@router.get("")
def conversations(
    db: Database, user: CurrentUser, limit: Limit = 20, offset: Offset = 0
) -> list[ConversationView]:
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [view(db, row) for row in rows]


@router.get("/{cid}")
def detail(cid: UUID, db: Database, user: CurrentUser) -> ConversationView:
    return view(db, owned(db, user.id, cid))


@router.get("/{cid}/messages")
def history(
    cid: UUID, db: Database, user: CurrentUser, limit: Limit = 50, offset: Offset = 0
) -> list[MessageView]:
    owned(db, user.id, cid)
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == cid)
        .order_by(Message.created_at, Message.id)
        .limit(limit)
        .offset(offset)
    )
    return [MessageView.model_validate(row, from_attributes=True) for row in rows]


async def stream(submit):
    events = asyncio.Queue()

    def emit(event, data):
        events.put_nowait((event, data))

    async def produce():
        try:
            result = await submit(emit)
            if result.error:
                emit("run.error", {"code": result.error})
            msg = result.assistant_message
            for line in msg.content.splitlines(keepends=True):
                emit("assistant.delta", {"text": line})
            emit("assistant.message", msg.model_dump(mode="json"))
            if result.pending_approval:
                emit("approval.required", result.pending_approval.model_dump(mode="json"))
            for card in msg.cards:
                if hasattr(card, "order_id"):
                    emit("order.updated", card.model_dump(mode="json"))
            emit("run.completed", result.model_dump(mode="json"))
        except Exception as exc:  # noqa: BLE001 - redact transport and provider exceptions
            emit(
                "run.error", {"code": exc.code if isinstance(exc, CommerceError) else "RUN_FAILED"}
            )
        finally:
            events.put_nowait(None)

    task = asyncio.create_task(produce())
    sequence = 0
    try:
        while (item := await events.get()) is not None:
            sequence += 1
            name, data = item
            yield f"id: {sequence}\nevent: {name}\ndata: {json.dumps(data)}\n\n"
    finally:
        # A disconnected client must never cause automatic re-submission of a write.
        await asyncio.shield(task)


async def submit(request, db, user, config, credentials, cid, body, approval_id=None):
    if not config.agent_enabled:
        raise CommerceError("AGENT_DISABLED", "Chat unavailable", 503)
    owner = user.id
    owned(db, owner, cid)
    # Bind free-text decisions to the approval visible at request arrival. Two
    # concurrent "yes" messages must never advance two different stages.
    if isinstance(body, Send):
        approval_id = db.scalar(
            select(AgentApproval.id).where(
                AgentApproval.conversation_id == cid, AgentApproval.status == "PENDING"
            )
        )
    url = db.get_bind().engine.url
    db.close()
    provider = getattr(request.app.state, "planner", None) or OpenAIPlanner(config)

    async def run(emit):
        return await run_turn(
            url, cid, owner, config, provider, credentials.credentials, body, approval_id, emit
        )

    if "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(
            stream(run),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    return await run(lambda *_: None)


STREAM = {200: {"content": {"text/event-stream": {}}}}


@router.post("/{cid}/messages", response_model=Reply, responses=STREAM)
async def send(
    cid: UUID,
    body: Send,
    request: Request,
    db: Database,
    user: CurrentUser,
    config: Config,
    credentials: Bearer,
):
    return await submit(request, db, user, config, credentials, cid, body)


@router.post("/{cid}/approvals/{approval_id}/resume", response_model=Reply, responses=STREAM)
async def resume(
    cid: UUID,
    approval_id: UUID,
    body: Decision,
    request: Request,
    db: Database,
    user: CurrentUser,
    config: Config,
    credentials: Bearer,
):
    return await submit(request, db, user, config, credentials, cid, body, approval_id)

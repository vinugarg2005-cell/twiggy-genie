import re
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.accounts import Input
from app.schemas.cart import CartView, Line
from app.schemas.discovery import DishResult, RestaurantResult
from app.schemas.orders import DeliveryAddress, OrderView


class Send(Input):
    client_message_id: UUID
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def safe(cls, text):
        if not text.strip() or re.search(r"(?i)bearer\s+|sk-[\w-]{10,}|eyJ[\w-]+\.[\w-]+\.", text):
            raise ValueError("Enter a message without credentials")
        return text.strip()


class Decision(Input):
    client_request_id: UUID
    decision: Literal["approve", "reject"]


class ApprovalView(BaseModel):
    approval_id: UUID
    type: Literal["BUDGET_OVERRIDE", "PLACE_ORDER", "HIGH_VALUE_ORDER", "CANCEL_ORDER"]
    expires_at: datetime
    amount: Decimal
    currency: Literal["INR"] = "INR"
    cart_revision: int | None = None
    order_id: UUID | None = None
    items: list[Line] = []
    change: str | None = None
    delivery_address: DeliveryAddress | None = None
    eta_minutes: int | None = None


class ConversationView(BaseModel):
    conversation_id: UUID
    created_at: datetime
    pending_approval: ApprovalView | None = None


class MessageView(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    cards: list[DishResult | RestaurantResult | OrderView] = []


class Metrics(BaseModel):
    provider: str
    model: str
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: Decimal | None = None
    latency_ms: int = 0
    llm_latency_ms: int = 0
    iterations: int = 0
    tool_calls: int = 0
    constraint_violations: list[str] = []


class Trace(BaseModel):
    name: str
    status: str
    latency_ms: int


class Reply(BaseModel):
    conversation_id: UUID
    run_id: UUID
    status: Literal["COMPLETED", "AWAITING_APPROVAL", "FAILED", "UNCERTAIN"]
    assistant_message: MessageView
    cart: CartView | None = None
    pending_approval: ApprovalView | None = None
    tools: list[Trace]
    metrics: Metrics
    error: str | None = None

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool

from app.schemas.accounts import Budget, Input
from app.schemas.guardrails import Constraints

Quantity = Annotated[int, Field(strict=True, gt=0, le=999)]
Revision = Annotated[int, Field(strict=True, ge=0)]


class Approval(Input):
    cart_revision: Revision
    approved_amount: Budget
    approved: StrictBool


class Change(Input):
    constraints: Constraints = Field(default_factory=Constraints)
    budget_approval: Approval | None = None


class Add(Change):
    dish_id: str
    quantity: Quantity = 1


class SetQuantity(Change):
    quantity: Quantity


class Replace(Change):
    dish_id: str
    quantity: Quantity | None = None


class ChangePreferences(Input):
    cart_revision: Revision
    confirm_change: StrictBool
    constraints: Constraints


class Line(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class CartView(BaseModel):
    cart_id: UUID
    restaurant_id: str | None
    revision: int
    items: list[Line]
    total: Decimal
    currency: str = "INR"
    eta_minutes: int | None
    constraints: Constraints
    warnings: list[str]
    requires_budget_approval: bool
    checkout_allowed: bool

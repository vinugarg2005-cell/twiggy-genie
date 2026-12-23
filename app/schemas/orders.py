from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, StrictBool

from app.schemas.accounts import City, Input
from app.schemas.cart import CartView, Line, Revision


class DeliveryAddress(BaseModel):
    city: City
    text: str | None = None
    lat: float
    lng: float
    source: Literal["address", "city_center"]


class PreviewRequest(Input):
    cart_revision: Revision


class Preview(CartView):
    confirmation_id: UUID
    expires_at: datetime
    delivery_address: DeliveryAddress
    requires_confirmation: bool = True
    requires_high_value_confirmation: bool


class Consent(Input):
    confirmation_id: UUID
    consent: StrictBool


class Pending(BaseModel):
    status: Literal["HIGH_VALUE_CONFIRMATION_REQUIRED"] = "HIGH_VALUE_CONFIRMATION_REQUIRED"
    order_placed: Literal[False] = False
    confirmation_id: UUID
    total: Decimal
    expires_at: datetime


Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class OrderView(BaseModel):
    order_id: UUID
    restaurant_id: str
    status: Status
    total: Decimal
    currency: str
    items: list[Line]
    delivery_address: DeliveryAddress
    eta_minutes: int | None
    created_at: datetime
    cancelled_at: datetime | None
    can_cancel: bool

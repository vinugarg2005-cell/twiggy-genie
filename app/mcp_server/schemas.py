from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.schemas.accounts import Budget, Input
from app.schemas.cart import Add, Change, Quantity, Revision, SetQuantity
from app.schemas.catalog import RestaurantID
from app.schemas.discovery import Search
from app.schemas.guardrails import Constraints

DishID = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]


class Menu(Search):
    restaurant_id: RestaurantID


class AddItem(Add):
    expected_revision: Revision | None = None
    dish_id: DishID


class UpdateItem(SetQuantity):
    expected_revision: Revision | None = None
    dish_id: DishID


class RemoveItem(Input):
    expected_revision: Revision | None = None
    dish_id: DishID


class ReplaceItem(Change):
    expected_revision: Revision | None = None
    dish_id: DishID
    replacement_dish_id: DishID
    quantity: Quantity | None = None


class ApproveBudget(Input):
    expected_revision: Revision | None = None
    cart_revision: Revision
    approved_amount: Budget


class PreviewOrder(Input):
    constraints: Constraints | None = None
    cart_revision: Revision | None = Field(
        default=None, description="Expected cart revision. Omit to preview the current locked cart."
    )


class Confirmation(Input):
    confirmation_id: UUID = Field(
        description="Unexpired ID returned by preview_order for this exact proposal."
    )


class OrderID(Input):
    order_id: UUID

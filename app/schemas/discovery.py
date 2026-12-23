from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, model_validator

from app.schemas.accounts import Budget, City
from app.schemas.catalog import Allergen, Rating
from app.schemas.guardrails import Constraints, Spice


class Search(Constraints):
    city: City | None = None
    restaurant_name: str | None = Field(None, max_length=150)
    cuisine: str | None = Field(None, max_length=100)
    dish_name: str | None = Field(None, max_length=150)
    min_price: Budget | None = None
    max_price: Budget | None = None
    min_rating: Rating | None = None
    min_spice: Spice | None = None
    sort_by: Literal["price", "eta", "rating"] = "rating"
    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0)

    @model_validator(mode="after")
    def check_bounds(self):
        for lower, upper in [(self.min_price, self.max_price), (self.min_spice, self.max_spice)]:
            if lower is not None and upper is not None and lower > upper:
                raise ValueError("Minimum exceeds maximum")
        return self


class RestaurantInfo(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    city: str
    rating: Decimal
    is_open: bool
    open_hours: str
    price_band: int


class RestaurantResult(RestaurantInfo):
    min_price: Decimal
    eta_minutes: int
    matching_dishes: int


class DishResult(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[Allergen]
    spice_level: Spice
    price: Decimal
    rating: Decimal
    prep_minutes: int
    eta_minutes: int
    is_orderable: bool
    reasons: list[str] = Field(default_factory=list)


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int

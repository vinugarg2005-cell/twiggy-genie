from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

RestaurantID = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
Rating = Annotated[Decimal, Field(ge=0, le=5, decimal_places=1)]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


class DatasetRow(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_min_length=1)
    name: str
    rating: Rating


class RestaurantRow(DatasetRow):
    id: RestaurantID
    city: str
    cuisine: str
    description: str
    lat: Decimal = Field(ge=-90, le=90, decimal_places=6)
    lng: Decimal = Field(ge=-180, le=180, decimal_places=6)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRow(DatasetRow):
    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: RestaurantID
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[Allergen]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)

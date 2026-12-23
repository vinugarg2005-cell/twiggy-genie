from typing import Annotated

from pydantic import Field

from app.schemas.accounts import Allergens, Budget, Diet, Input

Spice = Annotated[int, Field(ge=0, le=5)]


class Constraints(Input):
    diet: Diet | None = None
    exclude_allergens: Allergens = Field(default_factory=list)
    max_budget: Budget | None = None
    max_spice: Spice | None = None
    max_eta_minutes: int | None = Field(default=None, gt=0)

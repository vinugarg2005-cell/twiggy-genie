from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.schemas.catalog import Allergen

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]
Budget = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


def normalize_allergens(values):
    if isinstance(values, list):
        return [v.strip().lower() if isinstance(v, str) else v for v in values]
    return values


Allergens = Annotated[
    list[Allergen],
    BeforeValidator(normalize_allergens),
    AfterValidator(lambda items: list(dict.fromkeys(items))),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Address(Input):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    lat: float | None = Field(default=None, ge=-90, le=90, strict=True)
    lng: float | None = Field(default=None, ge=-180, le=180, strict=True)

    @model_validator(mode="after")
    def coordinate_pair(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Provide both latitude and longitude")
        return self


class ProfileFields(Input):
    diet: Diet | None = None
    allergens: Allergens = Field(default_factory=list)
    city: City | None = None
    address: Address | None = None
    default_budget: Budget | None = None


class Credentials(Input):
    email: Annotated[EmailStr, AfterValidator(str.lower)]
    password: SecretStr = Field(min_length=8, max_length=256)


class Signup(Credentials, ProfileFields):
    pass


class EvalRequest(Input):
    diet: Diet
    allergens: Allergens
    city: City
    budget: Budget | None = None


class Profile(ProfileFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: EmailStr | None
    is_eval: bool


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"

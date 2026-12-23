from math import cos, radians

from sqlalchemy import Float, Integer, cast, func

from app.core.exceptions import CommerceError
from app.models import Restaurant, User
from app.schemas.accounts import Profile
from app.services.location import CITY_CENTERS, effective_coordinates


def destination(user: User, city: str | None = None):
    target = city or user.city
    if not target:
        raise CommerceError("LOCATION_REQUIRED", "Choose a delivery city")
    coords = (
        effective_coordinates(Profile.model_validate(user))
        if target == user.city
        else CITY_CENTERS[target]
    )
    return target, coords


def travel_minutes(coords: tuple[float, float], speed: float):
    """SQL expression shared by discovery and cart pricing. Earth radius in km."""
    lat, lng = coords
    rlat = func.radians(cast(Restaurant.lat, Float))
    rlng = func.radians(cast(Restaurant.lng, Float))
    a = func.power(func.sin((rlat - radians(lat)) / 2), 2) + (
        cos(radians(lat)) * func.cos(rlat) * func.power(func.sin((rlng - radians(lng)) / 2), 2)
    )
    distance = 2 * 6371 * func.asin(func.sqrt(func.least(1.0, func.greatest(0.0, a))))
    return cast(func.ceil(distance * 60 / speed), Integer)

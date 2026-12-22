from app.schemas.accounts import Profile

# Frozen means of the v1 restaurant coordinates per city, rounded to six places.
CITY_CENTERS = {
    "Bengaluru": (12.968014, 77.587095),
    "Chennai": (13.068930, 80.274672),
    "Delhi": (28.622484, 77.214566),
    "Hyderabad": (17.389228, 78.480360),
    "Mumbai": (19.058968, 72.878222),
    "Pune": (18.511590, 73.874473),
}


def effective_coordinates(profile: Profile) -> tuple[float, float] | None:
    address = profile.address
    if address and address.lat is not None and address.lng is not None:
        return address.lat, address.lng
    if profile.is_eval and profile.city:
        return CITY_CENTERS[profile.city]
    return None

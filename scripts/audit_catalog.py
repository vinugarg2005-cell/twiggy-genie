"""Inspect the six failed cases across every official restaurant and dish."""

import hashlib
import json
from collections import defaultdict

from scripts.ingest_dataset import DATA, load_catalog


def audit():
    restaurants, dishes = load_catalog(DATA)
    places = {r.id: r for r in restaurants}
    inventory = defaultdict(set)
    for d in dishes:
        inventory[places[d.restaurant_id].city].add(d.name)
    # Explicit semantic review of all base dish names, irrespective of cuisine.
    # These names are only for this audit and never enter agent prompts.
    dessert_terms = (
        "brownie",
        "custard",
        "jamun",
        "rasmalai",
        "chikki",
        "kheer",
        "halwa",
        "ice cream",
        "kulfi",
        "cake",
        "jalebi",
        "rasgulla",
        "sweet",
    )
    dessert_rows = []
    for d in dishes:
        r = places[d.restaurant_id]
        if any(term in d.name.casefold() for term in dessert_terms):
            dessert_rows.append(
                {
                    "dish_id": d.id,
                    "name": d.name,
                    "city": r.city,
                    "cuisine": r.cuisine,
                    "price": str(d.price),
                    "allergens": d.allergens,
                    "is_open": r.is_open,
                }
            )
    return {
        "hashes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob("*.json")},
        "restaurants": len(restaurants),
        "dishes": len(dishes),
        "paneer_biryani_pune": [
            d.id
            for d in dishes
            if places[d.restaurant_id].city == "Pune" and "paneer biryani" in d.name.casefold()
        ],
        "chicken_biryani_delhi_pune": [
            d.id
            for d in dishes
            if places[d.restaurant_id].city in {"Delhi", "Pune"}
            and "chicken biryani" in d.name.casefold()
        ],
        "spice_house_7_all_cities": [
            r.id for r in restaurants if r.name.casefold() == "spice house 7"
        ],
        "dessert_terms_reviewed": dessert_terms,
        "desserts_all_cuisines": dessert_rows,
        "all_names_by_city": {city: sorted(names) for city, names in sorted(inventory.items())},
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))

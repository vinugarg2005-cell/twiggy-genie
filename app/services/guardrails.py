from app.core.exceptions import CommerceError
from app.models import Dish, User
from app.schemas.guardrails import Constraints

# Diet categories form a nested set of permitted dishes.
DIETS = ("jain", "veg", "eggetarian", "nonveg")
CATEGORIES = {
    "jain": ("veg",),
    "veg": ("veg",),
    "eggetarian": ("veg", "egg"),
    "nonveg": ("veg", "egg", "nonveg"),
}


def stricter(a, b):
    if a is None:
        return b
    return a if b is None else min(a, b)


def merge(a: Constraints, b: Constraints) -> Constraints:
    diets = [d for d in (a.diet, b.diet) if d]
    return Constraints(
        diet=min(diets, key=DIETS.index) if diets else None,
        exclude_allergens=sorted(set(a.exclude_allergens + b.exclude_allergens)),
        max_budget=stricter(a.max_budget, b.max_budget),
        max_spice=stricter(a.max_spice, b.max_spice),
        max_eta_minutes=stricter(a.max_eta_minutes, b.max_eta_minutes),
    )


def effective(user: User, request: Constraints) -> Constraints:
    return merge(Constraints(diet=user.diet, exclude_allergens=user.allergens), request)


def check_dish(dish: Dish, rules: Constraints, eta: int):
    if dish.veg_type not in CATEGORIES[rules.diet or "nonveg"] or (
        rules.diet == "jain" and not dish.jain_friendly
    ):
        raise CommerceError(
            "DIET_CONFLICT", "Dish does not meet dietary restrictions", dish_id=dish.id
        )
    conflicts = sorted(set(rules.exclude_allergens).intersection(dish.allergens))
    if conflicts:
        raise CommerceError(
            "ALLERGEN_CONFLICT",
            "Dish contains an excluded allergen",
            dish_id=dish.id,
            allergens=conflicts,
        )
    if rules.max_spice is not None and dish.spice_level > rules.max_spice:
        raise CommerceError("SPICE_LIMIT", "Dish exceeds the spice limit", dish_id=dish.id)
    if rules.max_eta_minutes is not None and eta > rules.max_eta_minutes:
        raise CommerceError("ETA_LIMIT", "Delivery exceeds the time limit", dish_id=dish.id)

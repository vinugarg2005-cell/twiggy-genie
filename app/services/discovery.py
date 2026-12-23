from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import CommerceError, missing
from app.models import Cart, Dish, Restaurant, User
from app.schemas.discovery import DishResult, Page, RestaurantInfo, RestaurantResult, Search
from app.schemas.guardrails import Constraints
from app.services.delivery import destination, travel_minutes
from app.services.guardrails import CATEGORIES, check_dish, effective, merge, stricter


def rules_for(db, user, filters):
    stored = db.scalar(select(Cart.constraints).where(Cart.user_id == user.id))
    return effective(user, merge(Constraints.model_validate(stored or {}), filters))


def info(r):
    return RestaurantInfo(
        restaurant_id=r.id,
        name=r.name,
        cuisine=r.cuisine,
        city=r.city,
        rating=r.rating,
        is_open=r.is_open,
        open_hours=r.open_hours,
        price_band=r.price_band,
    )


def restaurant(db, restaurant_id):
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise missing("Restaurant")
    return info(r)


def dish_result(d, r, eta, reasons):
    return DishResult(
        dish_id=d.id,
        name=d.name,
        restaurant_id=r.id,
        restaurant_name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        allergens=d.allergens,
        spice_level=d.spice_level,
        price=d.price,
        rating=d.rating,
        prep_minutes=d.prep_minutes,
        eta_minutes=eta,
        is_orderable=not reasons,
        reasons=reasons,
    )


def dish(db, user, dish_id, speed):
    city, coords = destination(user)
    row = db.execute(
        select(Dish, Restaurant, Dish.prep_minutes + travel_minutes(coords, speed))
        .join_from(Dish, Restaurant)
        .where(Dish.id == dish_id)
    ).one_or_none()
    if row is None:
        raise missing("Dish")
    d, r, eta = row
    reasons = []
    if not r.is_open:
        reasons.append("RESTAURANT_CLOSED")
    if r.city != city:
        reasons.append("CITY_MISMATCH")
    rules = rules_for(db, user, Constraints())
    try:
        check_dish(d, rules, eta)
    except CommerceError as exc:
        reasons.append(exc.code)
    if rules.max_budget is not None and d.price > rules.max_budget:
        reasons.append("MAX_BUDGET_EXCEEDED")
    return dish_result(d, r, eta, reasons)


def search(
    db: Session, user: User, q: Search, speed: float, *, restaurants=False, restaurant_id=None
):
    city, coords = destination(user, q.city)
    rules = rules_for(db, user, q)
    eta = Dish.prep_minutes + travel_minutes(coords, speed)
    rating = Restaurant.rating if restaurants else Dish.rating
    conditions = [
        Restaurant.city == city,
        Restaurant.is_open,
        Dish.veg_type.in_(CATEGORIES[rules.diet or "nonveg"]),
    ]
    if restaurant_id:
        restaurant(db, restaurant_id)
        conditions.append(Restaurant.id == restaurant_id)
    if rules.diet == "jain":
        conditions.append(Dish.jain_friendly)
    if rules.exclude_allergens:
        conditions.append(~Dish.allergens.overlap(rules.exclude_allergens))
    for column, value in [
        (Restaurant.name, q.restaurant_name),
        (Restaurant.cuisine, q.cuisine),
        (Dish.name, q.dish_name),
    ]:
        if value:
            conditions.append(column.icontains(value, autoescape=True))
    for column, lower, upper in [
        (Dish.price, q.min_price, stricter(q.max_price, rules.max_budget)),
        (Dish.spice_level, q.min_spice, rules.max_spice),
        (eta, None, rules.max_eta_minutes),
        (rating, q.min_rating, None),
    ]:
        if lower is not None:
            conditions.append(column >= lower)
        if upper is not None:
            conditions.append(column <= upper)
    if restaurants:
        price, time = func.min(Dish.price), func.min(eta)
        query = select(Restaurant, price, time, func.count(Dish.id)).group_by(Restaurant.id)
        key = Restaurant.id
    else:
        price, time = Dish.price, eta
        query = select(Dish, Restaurant, eta)
        key = Dish.id
    query = query.join_from(Restaurant, Dish).where(*conditions)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    sort = {"rating": rating.desc(), "price": price, "eta": time}[q.sort_by]
    rows = db.execute(query.order_by(sort, key).limit(q.limit).offset(q.offset))
    if restaurants:
        items = [
            RestaurantResult(**info(r).model_dump(), min_price=p, eta_minutes=t, matching_dishes=n)
            for r, p, t, n in rows
        ]
    else:
        items = [
            dish_result(d, r, t, ["CITY_MISMATCH"] if r.city != user.city else [])
            for d, r, t in rows
        ]
    return Page(items=items, total=total, limit=q.limit, offset=q.offset)

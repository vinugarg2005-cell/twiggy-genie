from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import Config, CurrentUser, Database
from app.schemas.discovery import DishResult, Page, RestaurantInfo, RestaurantResult, Search
from app.services import discovery

router = APIRouter(prefix="/api", tags=["Discovery"])
Filters = Annotated[Search, Query()]


@router.get("/restaurants")
def restaurants(
    q: Filters, user: CurrentUser, db: Database, config: Config
) -> Page[RestaurantResult]:
    return discovery.search(db, user, q, config.delivery_speed_kmph, restaurants=True)


@router.get("/restaurants/{restaurant_id}")
def details(restaurant_id: str, user: CurrentUser, db: Database) -> RestaurantInfo:
    return discovery.restaurant(db, restaurant_id)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(
    restaurant_id: str, q: Filters, user: CurrentUser, db: Database, config: Config
) -> Page[DishResult]:
    return discovery.search(db, user, q, config.delivery_speed_kmph, restaurant_id=restaurant_id)


@router.get("/dishes")
def dishes(q: Filters, user: CurrentUser, db: Database, config: Config) -> Page[DishResult]:
    return discovery.search(db, user, q, config.delivery_speed_kmph)


@router.get("/dishes/{dish_id}")
def detail(dish_id: str, user: CurrentUser, db: Database, config: Config) -> DishResult:
    return discovery.dish(db, user, dish_id, config.delivery_speed_kmph)

from fastapi import APIRouter

from app.api.dependencies import Config, CurrentUser, Database
from app.schemas.cart import Add, Approval, CartView, ChangePreferences, Replace, SetQuantity
from app.services import cart

router = APIRouter(prefix="/api/cart", tags=["Cart"])


@router.get("")
def get_cart(db: Database, user: CurrentUser, config: Config) -> CartView:
    owner, basket = cart.lock_cart(db, user.id)
    result = cart.current(db, owner, basket, config.delivery_speed_kmph, allow_invalid=True)
    db.commit()
    return result


def modify(db, user, config, change=None, **kwargs):
    result = cart.edit(db, user.id, config.delivery_speed_kmph, change, **kwargs)
    db.commit()
    return result


@router.post("/items")
def add(data: Add, db: Database, user: CurrentUser, config: Config) -> CartView:
    return modify(db, user, config, data)


@router.patch("/items/{dish_id}")
def update(
    dish_id: str, data: SetQuantity, db: Database, user: CurrentUser, config: Config
) -> CartView:
    return modify(db, user, config, data, dish_id=dish_id)


@router.post("/items/{dish_id}/replace")
def replace(
    dish_id: str, data: Replace, db: Database, user: CurrentUser, config: Config
) -> CartView:
    return modify(db, user, config, data, dish_id=dish_id)


@router.delete("/items/{dish_id}")
def remove(dish_id: str, db: Database, user: CurrentUser, config: Config) -> CartView:
    return modify(db, user, config, dish_id=dish_id)


@router.delete("")
def clear(db: Database, user: CurrentUser, config: Config) -> CartView:
    return modify(db, user, config, clear=True)


@router.put("/constraints")
def change_constraints(
    data: ChangePreferences, db: Database, user: CurrentUser, config: Config
) -> CartView:
    return modify(db, user, config, data)


@router.post("/approve-budget")
def approve_budget(data: Approval, db: Database, user: CurrentUser, config: Config) -> CartView:
    return modify(db, user, config, data)

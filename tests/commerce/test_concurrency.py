from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import CommerceError
from app.models import Cart, CartItem, Order, OrderConfirmation, User
from app.schemas.cart import Add
from app.services import cart, checkout
from scripts.ingest_dataset import ingest


@pytest.fixture(scope="module")
def catalog(race_engine):
    with race_engine.begin() as conn:
        ingest(conn)
    return race_engine


def new_user(engine):
    with Session(engine) as db, db.begin():
        user = User(city="Bengaluru", is_eval=True, diet="veg")
        db.add(user)
        db.flush()
        return user.id


def race(engine, operation):
    ready = Barrier(2, timeout=10)

    def worker(index):
        with Session(engine) as db:
            try:
                with db.begin():
                    db.execute(text("SET LOCAL lock_timeout = '5s'"))
                    pid = db.scalar(select(func.pg_backend_pid()))
                    ready.wait()
                    operation(db, index)
                return pid, "ok"
            except CommerceError as exc:
                return pid, exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))
    assert results[0][0] != results[1][0]
    return [result for pid, result in results]


@pytest.mark.parametrize("different,high", [(False, False), (True, False), (False, True)])
def test_duplicate_checkout(catalog, settings, different, high):
    uid = new_user(catalog)
    with Session(catalog) as db, db.begin():
        cart.edit(db, uid, 25, Add(dish_id="D0001", quantity=6 if high else 1))
        first = checkout.preview(db, uid, 1, settings).confirmation_id
        second = checkout.preview(db, uid, 1, settings).confirmation_id if different else first
        if high:
            checkout.place_order(db, uid, first, settings, consent=True)

    def place(db, index):
        checkout.place_order(
            db, uid, [first, second][index], settings, consent=True, high_value=high
        )

    result = race(catalog, place)
    assert sorted(result) == ["STALE_CONFIRMATION" if different else "CONFIRMATION_CONSUMED", "ok"]
    with Session(catalog) as db:
        assert db.scalar(select(func.count()).select_from(Order).where(Order.user_id == uid)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(OrderConfirmation)
                .where(OrderConfirmation.user_id == uid, OrderConfirmation.consumed_at.is_not(None))
            )
            == 1
        )
        assert db.scalar(select(Cart.revision).where(Cart.user_id == uid)) == 2


def test_two_first_adds_do_not_lose_an_update(catalog):
    uid = new_user(catalog)

    def add(db, index):
        cart.edit(db, uid, 25, Add(dish_id="D0001"))

    assert race(catalog, add) == ["ok", "ok"]
    with Session(catalog) as db:
        assert db.execute(
            select(Cart.revision, CartItem.quantity).join(CartItem).where(Cart.user_id == uid)
        ).one() == (2, 2)


def test_edit_racing_checkout_never_changes_the_confirmed_order(catalog, settings):
    uid = new_user(catalog)
    with Session(catalog) as db, db.begin():
        cart.edit(db, uid, 25, Add(dish_id="D0001"))
        token = checkout.preview(db, uid, 1, settings).confirmation_id

    def edit_or_confirm(db, index):
        if index:
            cart.edit(db, uid, 25, Add(dish_id="D0001"))
        else:
            checkout.place_order(db, uid, token, settings, consent=True)

    checkout_result, edit_result = race(catalog, edit_or_confirm)
    assert edit_result == "ok"
    with Session(catalog) as db:
        total = db.scalar(select(Order.total).where(Order.user_id == uid))
        quantity = db.scalar(select(CartItem.quantity).join(Cart).where(Cart.user_id == uid))
        assert (checkout_result, total, quantity) in [
            ("ok", 343, 1),
            ("STALE_CONFIRMATION", None, 2),
        ]

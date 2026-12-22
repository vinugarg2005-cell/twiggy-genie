from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.models import Cart, CartItem, Order, OrderConfirmation, OrderItem, User
from scripts.ingest_dataset import ingest


def rejected(connection, statement, expected_code):
    with pytest.raises(IntegrityError) as error, connection.begin_nested():
        connection.execute(statement)
    assert error.value.orig.sqlstate == expected_code


def test_ownership_and_confirmation_invariants(connection):
    ingest(connection)
    owner, other, cart, order, second_order = (uuid4() for _ in range(5))
    connection.execute(insert(User), [{"id": uid, "is_eval": True} for uid in (owner, other)])
    connection.execute(
        insert(Cart).values(id=cart, user_id=owner, restaurant_id="R002", revision=2)
    )
    for oid in (order, second_order):
        connection.execute(
            insert(Order).values(
                id=oid,
                user_id=owner,
                restaurant_id="R002",
                total=300,
                status="placed",
                delivery_address={"text": "Home"},
            )
        )
    # D0001 belongs to R001. Existence of all three IDs alone is insufficient.
    item = {"restaurant_id": "R002", "dish_id": "D0001", "quantity": 1}
    rejected(connection, insert(CartItem).values(cart_id=cart, **item), "23503")
    rejected(
        connection,
        insert(OrderItem).values(order_id=order, dish_name="Dosa", unit_price=300, **item),
        "23503",
    )

    now = datetime.now(UTC)
    proposal = insert(OrderConfirmation).values(
        user_id=owner,
        cart_id=cart,
        cart_revision=2,
        proposed_order={"total": 300},
        created_at=now,
        expires_at=now + timedelta(minutes=1),
    )
    rejected(connection, proposal.values(user_id=other), "23503")
    rejected(connection, proposal.values(consumed_at=now, order_id=order), "23514")
    rejected(connection, proposal.values(consented_at=now + timedelta(minutes=1)), "23514")
    consent = proposal.values(consented_at=now)
    rejected(
        connection, consent.values(order_id=order, consumed_at=now + timedelta(minutes=2)), "23514"
    )
    connection.execute(consent.values(order_id=order, consumed_at=now))
    rejected(connection, consent.values(order_id=second_order, consumed_at=now), "23505")

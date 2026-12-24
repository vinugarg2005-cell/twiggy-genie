"""Checkout operations share the caller's transaction. Commit only a successful result."""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.exceptions import CommerceError, missing
from app.models import Order, OrderConfirmation, OrderItem
from app.schemas.guardrails import Constraints
from app.schemas.orders import Pending, Preview
from app.services import cart, orders
from app.services.delivery import destination
from app.services.simulator import utcnow


def snapshot(user, basket, view):
    city, (lat, lng) = destination(user)
    return {
        "cart": view.model_dump(mode="json"),
        "address": {
            **(user.address or {}),
            "city": city,
            "lat": lat,
            "lng": lng,
            "source": "address" if (user.address or {}).get("lat") is not None else "city_center",
        },
        "profile": {
            "diet": user.diet,
            "allergens": sorted(user.allergens),
            "default_budget": str(user.default_budget),
            "updated_at": user.updated_at.isoformat(),
        },
        "budget_approval": basket.budget_approval,
    }


def preview(db, user_id, cart_revision, config, clock=utcnow, *, constraints=None):
    user, basket = cart.lock_cart(db, user_id)
    if cart_revision is not None and cart_revision != basket.revision:
        raise CommerceError("STALE_CART", "Refresh the cart")
    view = cart.current(db, user, basket, config.delivery_speed_kmph, constraints=constraints)
    if not view.items:
        raise CommerceError("EMPTY_CART", "Add an item before preview")
    if view.requires_budget_approval:
        raise CommerceError(
            "BUDGET_APPROVAL_REQUIRED",
            "Approve the current total before preview",
            cart_revision=basket.revision,
            approved_amount=str(view.total),
        )
    proposal = snapshot(user, basket, view)
    now = clock()
    approval = basket.budget_approval
    confirmation = OrderConfirmation(
        user_id=user.id,
        cart_id=basket.id,
        cart_revision=basket.revision,
        proposed_order=proposal,
        created_at=now,
        expires_at=now + timedelta(seconds=config.confirmation_ttl_seconds),
        budget_approved_at=datetime.fromisoformat(approval["at"]) if approval else None,
    )
    db.add(confirmation)
    db.flush()
    return Preview(
        **view.model_dump(),
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        delivery_address=proposal["address"],
        requires_high_value_confirmation=view.total > 2000,
    )


def place_order(
    db, user_id, confirmation_id, config, *, consent: bool, high_value=False, clock=utcnow
):
    """A caller must obtain consent outside the model before invoking either step."""
    if consent is not True:
        raise CommerceError("CONSENT_REQUIRED", "Explicit consent required", 422)
    user, basket = cart.lock_cart(db, user_id)
    query = select(OrderConfirmation).where(
        OrderConfirmation.id == confirmation_id,
        OrderConfirmation.user_id == user_id,
        OrderConfirmation.cart_id == basket.id,
    )
    token = db.scalar(query)
    if not token:
        raise missing("Confirmation")
    if token.consumed_at:
        raise CommerceError("CONFIRMATION_CONSUMED", "Order already placed")
    if token.invalidated_at or token.cart_revision != basket.revision:
        raise CommerceError("STALE_CONFIRMATION", "Order details changed. Preview again")
    # Reapply any extra preview restrictions to the live cart under the same locks.
    approved_rules = Constraints.model_validate(token.proposed_order["cart"]["constraints"])
    view = cart.current(db, user, basket, config.delivery_speed_kmph, constraints=approved_rules)
    # Catalog writers invalidate previews in a trigger. Acquire their row locks first
    # to avoid lock inversion, then refresh the confirmation after any wait.
    token = db.scalar(query.with_for_update().execution_options(populate_existing=True))
    if (
        token.invalidated_at
        or not view.checkout_allowed
        or snapshot(user, basket, view) != token.proposed_order
    ):
        raise CommerceError("STALE_CONFIRMATION", "Order details changed. Preview again")
    # Check the live clock after acquiring the catalog locks, not the transaction start time.
    now = clock()
    if now >= token.expires_at:
        raise CommerceError("CONFIRMATION_EXPIRED", "Preview expired", 410)
    if high_value:
        if view.total <= 2000 or not token.consented_at:
            raise CommerceError("INVALID_CONFIRMATION_STEP", "Initial high-value consent required")
        token.high_value_consented_at = now
    else:
        if token.consented_at:
            raise CommerceError("ALREADY_CONFIRMED", "Use the separate high-value confirmation")
        token.consented_at = now
        if view.total > 2000:
            db.flush()
            return Pending(confirmation_id=token.id, total=view.total, expires_at=token.expires_at)

    order = Order(
        user_id=user_id,
        restaurant_id=basket.restaurant_id,
        total=view.total,
        status="PLACED",
        created_at=now,
        delivery_address=token.proposed_order["address"],
        simulation_seconds=list(config.simulation_seconds),
        eta_minutes=view.eta_minutes,
    )
    # Allocate the order before setting the linked, consumed confirmation fields together.
    db.add(order)
    db.flush([order])
    items = [
        OrderItem(
            order_id=order.id,
            restaurant_id=order.restaurant_id,
            dish_id=line.dish_id,
            dish_name=line.name,
            unit_price=line.unit_price,
            quantity=line.quantity,
        )
        for line in view.items
    ]
    db.add_all(items)
    token.order_id = order.id
    token.consumed_at = now
    db.flush()
    cart.reset(db, basket)
    return orders.view(order, items, now)

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import CommerceError, missing
from app.models import Cart, CartItem, Dish, OrderConfirmation, Restaurant, User
from app.schemas.cart import Add, Approval, CartView, ChangePreferences, Line, Replace, SetQuantity
from app.schemas.guardrails import Constraints
from app.services.delivery import destination, travel_minutes
from app.services.guardrails import check_dish, effective, merge


def lock_cart(db: Session, user_id):
    # Refresh the ORM identity loaded by authentication after waiting for any prior writer.
    user = db.scalars(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    cart = db.scalar(
        select(Cart)
        .where(Cart.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.flush()
    return user, cart


def view_cart(db, user_id, speed):
    user, basket = lock_cart(db, user_id)
    return current(db, user, basket, speed, allow_invalid=True)


def quantities(db, cart):
    return dict(
        db.execute(
            select(CartItem.dish_id, CartItem.quantity).where(CartItem.cart_id == cart.id)
        ).all()
    )


def quote(db, user, cart, items, preferences, speed, *, allow_invalid=False):
    rules = effective(user, preferences)
    lines = []
    warnings = []
    restaurant_id = None
    eta = None
    if items:
        try:
            city, coords = destination(user)
        except CommerceError:
            if not allow_invalid:
                raise
            city, coords = None, (0, 0)
            warnings.append("LOCATION_REQUIRED")
        rows = db.execute(
            select(Dish, Restaurant, travel_minutes(coords, speed))
            .join_from(Dish, Restaurant)
            .where(Dish.id.in_(items))
            .order_by(Dish.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        ).all()
        if len(rows) != len(items):
            raise missing("Dish")
        restaurant_id = rows[0][1].id
        if any(r.id != restaurant_id for _, r, _ in rows):
            raise CommerceError(
                "RESTAURANT_CONFLICT", "Clear your cart before changing restaurants"
            )
        for d, r, travel in rows:
            minutes = d.prep_minutes + travel
            if city:
                eta = max(eta or 0, minutes)
            try:
                if not r.is_open:
                    raise CommerceError("RESTAURANT_CLOSED", "Restaurant is closed")
                if city and r.city != city:
                    raise CommerceError("CITY_MISMATCH", "Restaurant is outside your delivery city")
                check_dish(d, rules, minutes)
            except CommerceError as exc:
                if not allow_invalid:
                    raise
                warnings.append(exc.code)
            lines.append(
                Line(
                    dish_id=d.id,
                    name=d.name,
                    quantity=items[d.id],
                    unit_price=d.price,
                    line_total=d.price * items[d.id],
                )
            )
    total = sum((line.line_total for line in lines), Decimal("0.00"))
    if rules.max_budget is not None and total > rules.max_budget:
        if not allow_invalid:
            raise CommerceError(
                "MAX_BUDGET_EXCEEDED",
                "Total exceeds the explicit maximum",
                total=str(total),
                max_budget=str(rules.max_budget),
            )
        warnings.append("MAX_BUDGET_EXCEEDED")
    valid = bool(lines) and not warnings
    over = user.default_budget is not None and total > user.default_budget
    if over:
        warnings.append("DEFAULT_BUDGET_EXCEEDED")
    if total > 2000:
        warnings.append("HIGH_VALUE_ORDER")
    approval = cart.budget_approval or {}
    requires = over and not (
        approval.get("revision") == cart.revision
        and approval.get("amount") == str(total)
        and approval.get("budget") == str(user.default_budget)
    )
    return CartView(
        cart_id=cart.id,
        restaurant_id=restaurant_id,
        revision=cart.revision,
        items=lines,
        total=total,
        eta_minutes=eta,
        constraints=preferences,
        warnings=list(dict.fromkeys(warnings)),
        requires_budget_approval=requires,
        checkout_allowed=valid and not requires,
    )


def current(db, user, cart, speed, *, allow_invalid=False, constraints=None):
    rules = Constraints.model_validate(cart.constraints)
    if constraints is not None:
        rules = merge(rules, constraints)
    return quote(
        db,
        user,
        cart,
        quantities(db, cart),
        rules,
        speed,
        allow_invalid=allow_invalid,
    )


def approve(user, cart, view, approval: Approval | None):
    if not approval or not approval.approved:
        raise CommerceError(
            "BUDGET_APPROVAL_REQUIRED",
            "Approve this exact projected total",
            cart_revision=cart.revision,
            approved_amount=str(view.total),
            default_budget=str(user.default_budget),
        )
    if approval.cart_revision != cart.revision or approval.approved_amount != view.total:
        raise CommerceError("APPROVAL_MISMATCH", "Cart revision or total changed")
    return {
        "revision": cart.revision,
        "amount": str(view.total),
        "budget": str(user.default_budget),
        "at": datetime.now(UTC).isoformat(),
    }


def invalidate(db, cart):
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=datetime.now(UTC))
    )


def save(db, cart, view, approval):
    invalidate(db, cart)
    previous = {
        row.dish_id: row for row in db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))
    }
    remaining = {line.dish_id for line in view.items}
    for dish_id in previous.keys() - remaining:
        db.delete(previous[dish_id])
    # Remove the last line before releasing the composite restaurant foreign key.
    db.flush()
    cart.restaurant_id = view.restaurant_id
    cart.revision += 1
    cart.constraints = view.constraints.model_dump(mode="json", exclude_defaults=True)
    cart.budget_approval = {**approval, "revision": cart.revision} if approval else None
    db.flush()
    for line in view.items:
        if line.dish_id in previous:
            previous[line.dish_id].quantity = line.quantity
            continue
        db.add(
            CartItem(
                cart_id=cart.id,
                restaurant_id=cart.restaurant_id,
                dish_id=line.dish_id,
                quantity=line.quantity,
            )
        )
    db.flush()


def reset(db, cart):
    invalidate(db, cart)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.revision += 1
    cart.constraints = {}
    cart.budget_approval = None
    db.flush()


def edit(db, user_id, speed, change=None, *, dish_id=None, clear=False, expected_revision=None):
    user, cart = lock_cart(db, user_id)
    if expected_revision is not None and cart.revision != expected_revision:
        raise CommerceError("STALE_CART", "The cart changed. Please review it again.")
    if clear:
        reset(db, cart)
        return current(db, user, cart, speed)
    items = quantities(db, cart)
    prefs = Constraints.model_validate(cart.constraints)
    if dish_id is not None and dish_id not in items:
        raise missing("Cart item")
    if isinstance(change, Approval):
        view = current(db, user, cart, speed)
        if not view.requires_budget_approval:
            raise CommerceError("APPROVAL_NOT_REQUIRED", "No outstanding budget warning")
        approval = approve(user, cart, view, change)
        invalidate(db, cart)
        cart.revision += 1
        cart.budget_approval = {**approval, "revision": cart.revision}
        return current(db, user, cart, speed)
    if isinstance(change, ChangePreferences):
        if not change.confirm_change or change.cart_revision != cart.revision:
            raise CommerceError(
                "PREFERENCE_CHANGE_REQUIRED", "Confirm changes against the current revision"
            )
        prefs = change.constraints
    elif change is None:
        del items[dish_id]
    else:
        prefs = merge(prefs, change.constraints)
        if isinstance(change, Add):
            items[change.dish_id] = items.get(change.dish_id, 0) + change.quantity
            if items[change.dish_id] > 999:
                raise CommerceError("QUANTITY_LIMIT", "Maximum quantity is 999")
        elif isinstance(change, Replace):
            if change.dish_id in items:
                raise CommerceError("DUPLICATE_ITEM", "Replacement already in cart")
            previous = items.pop(dish_id)
            items[change.dish_id] = change.quantity or previous
        elif isinstance(change, SetQuantity):
            if items[dish_id] == change.quantity and prefs == Constraints.model_validate(
                cart.constraints
            ):
                raise CommerceError("NO_CHANGE", "Quantity unchanged")
            items[dish_id] = change.quantity
    repair = change is None or isinstance(change, ChangePreferences)
    view = quote(db, user, cart, items, prefs, speed, allow_invalid=repair)
    if cart.restaurant_id and view.restaurant_id and cart.restaurant_id != view.restaurant_id:
        raise CommerceError("RESTAURANT_CONFLICT", "Clear your cart before changing restaurants")
    approval = None
    if not repair:
        if "DEFAULT_BUDGET_EXCEEDED" in view.warnings:
            approval = approve(user, cart, view, change.budget_approval)
        elif change.budget_approval is not None:
            raise CommerceError("APPROVAL_NOT_REQUIRED", "No outstanding budget warning")
    save(db, cart, view, approval)
    return current(db, user, cart, speed, allow_invalid=True)

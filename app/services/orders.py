from sqlalchemy import select

from app.core.exceptions import CommerceError, missing
from app.models import Order, OrderItem
from app.schemas.cart import Line
from app.schemas.orders import OrderView
from app.services.simulator import status_at, utcnow


def view(order, items, now):
    status = status_at(order, now)
    return OrderView(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        status=status,
        total=order.total,
        currency=order.currency,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        created_at=order.created_at,
        cancelled_at=order.cancelled_at,
        can_cancel=status in ("PLACED", "ACCEPTED"),
        items=[
            Line(
                dish_id=i.dish_id,
                name=i.dish_name,
                unit_price=i.unit_price,
                quantity=i.quantity,
                line_total=i.unit_price * i.quantity,
            )
            for i in items
        ],
    )


def history(db, user_id, limit, offset, clock=utcnow):
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc(), Order.id)
        .limit(limit)
        .offset(offset)
    ).all()
    by_order = {o.id: [] for o in orders}
    for item in db.scalars(
        select(OrderItem).where(OrderItem.order_id.in_(by_order.keys())).order_by(OrderItem.dish_id)
    ):
        by_order[item.order_id].append(item)
    now = clock()
    return [view(o, by_order[o.id], now) for o in orders]


def get_order(db, user_id, order_id, *, cancel=False, clock=utcnow):
    query = select(Order).where(Order.id == order_id, Order.user_id == user_id)
    if cancel:
        query = query.with_for_update().execution_options(populate_existing=True)
    order = db.scalar(query)
    if not order:
        raise missing("Order")
    now = clock()
    if cancel:
        if status_at(order, now) not in ("PLACED", "ACCEPTED"):
            raise CommerceError("CANCELLATION_CLOSED", "Order cannot be cancelled at this stage")
        order.cancelled_at = now
        order.status = "CANCELLED"
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
    )
    return view(order, items, now)

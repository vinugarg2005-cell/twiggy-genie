from app.mcp_server.context import CommerceContext
from app.mcp_server.schemas import Confirmation, OrderID, PreviewOrder
from app.schemas.orders import OrderView, Pending, Preview
from app.services import checkout, orders


def preview_order(ctx: CommerceContext, args: PreviewOrder) -> Preview:
    """Create an expiring proposal. Show the full preview to the user and request approval. This does not place the order."""
    return checkout.preview(
        ctx.db, ctx.user.id, args.cart_revision, ctx.config, constraints=args.constraints
    )


def place_order(ctx: CommerceContext, args: Confirmation) -> OrderView | Pending:
    """Sensitive. Call only after explicit user approval of this preview. Above INR 2,000, stop at HIGH_VALUE_CONFIRMATION_REQUIRED and ask again."""
    return checkout.place_order(ctx.db, ctx.user.id, args.confirmation_id, ctx.config, consent=True)


def confirm_high_value_order(ctx: CommerceContext, args: Confirmation) -> OrderView:
    """Sensitive. Only after a second distinct user approval of the pending high-value order, submit its original confirmation_id."""
    return checkout.place_order(
        ctx.db, ctx.user.id, args.confirmation_id, ctx.config, consent=True, high_value=True
    )


def track_order(ctx: CommerceContext, args: OrderID) -> OrderView:
    """Get the authenticated user's simulated order status and cancellation eligibility."""
    return orders.get_order(ctx.db, ctx.user.id, args.order_id)


def cancel_order(ctx: CommerceContext, args: OrderID) -> OrderView:
    """Sensitive. Cancel only at the user's explicit request. Cancellation is permanent and allowed only before preparation."""
    return orders.get_order(ctx.db, ctx.user.id, args.order_id, cancel=True)

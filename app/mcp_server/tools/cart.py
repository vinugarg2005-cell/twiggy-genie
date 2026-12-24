from app.mcp_server.context import CommerceContext
from app.mcp_server.schemas import AddItem, ApproveBudget, RemoveItem, ReplaceItem, UpdateItem
from app.schemas.accounts import Input
from app.schemas.cart import Approval, CartView, Replace
from app.services import cart


def view_cart(ctx: CommerceContext, args: Input) -> CartView:
    """Read the current cart, restrictions, revision, INR total and warnings."""
    return cart.view_cart(ctx.db, ctx.user.id, ctx.speed)


def add_to_cart(ctx: CommerceContext, args: AddItem) -> CartView:
    """Add a dish or increment its quantity. Carry request restrictions in constraints. Only retry with budget_approval after the user approves the exact total."""
    return cart.edit(ctx.db, ctx.user.id, ctx.speed, args, expected_revision=args.expected_revision)


def update_cart_item(ctx: CommerceContext, args: UpdateItem) -> CartView:
    """Set an existing line's absolute quantity (1–999). Obtain approval before supplying budget_approval."""
    return cart.edit(
        ctx.db,
        ctx.user.id,
        ctx.speed,
        args,
        dish_id=args.dish_id,
        expected_revision=args.expected_revision,
    )


def remove_from_cart(ctx: CommerceContext, args: RemoveItem) -> CartView:
    """Remove a requested dish from the cart without relaxing its constraints."""
    return cart.edit(
        ctx.db,
        ctx.user.id,
        ctx.speed,
        dish_id=args.dish_id,
        expected_revision=args.expected_revision,
    )


def replace_cart_item(ctx: CommerceContext, args: ReplaceItem) -> CartView:
    """Replace an existing dish atomically. Omit quantity to preserve it. Obtain approval before supplying budget_approval."""
    change = Replace(
        dish_id=args.replacement_dish_id,
        quantity=args.quantity,
        constraints=args.constraints,
        budget_approval=args.budget_approval,
    )
    return cart.edit(
        ctx.db,
        ctx.user.id,
        ctx.speed,
        change,
        dish_id=args.dish_id,
        expected_revision=args.expected_revision,
    )


def approve_budget(ctx: CommerceContext, args: ApproveBudget) -> CartView:
    """Sensitive. Only after explicit user approval, approve an existing cart's exact current total and revision. Cannot override a hard maximum."""
    approval = Approval(**args.model_dump(exclude={"expected_revision"}), approved=True)
    return cart.edit(
        ctx.db, ctx.user.id, ctx.speed, approval, expected_revision=args.expected_revision
    )

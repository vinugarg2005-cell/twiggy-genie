from app.mcp_server.context import CommerceContext
from app.mcp_server.schemas import Menu
from app.schemas.discovery import DishResult, Page, RestaurantResult, Search
from app.services import discovery


def search_restaurants(ctx: CommerceContext, args: Search) -> Page[RestaurantResult]:
    """Search open restaurants with eligible dishes. Spice bounds are inclusive (0–5). Query filters do not change cart restrictions."""
    return discovery.search(ctx.db, ctx.user, args, ctx.speed, restaurants=True)


def get_menu(ctx: CommerceContext, args: Menu) -> Page[DishResult]:
    """List eligible dishes for one restaurant, including prices, allergens and ETA. Use min_spice and max_spice for an inclusive range."""
    return discovery.search(ctx.db, ctx.user, args, ctx.speed, restaurant_id=args.restaurant_id)

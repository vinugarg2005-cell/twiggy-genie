"""Ground all commerce decisions in validated MCP results, never in model prose."""

import re
from decimal import Decimal
from uuid import UUID

from app.agent.mcp_client import ToolError, invoke
from app.schemas.guardrails import Constraints
from app.services.guardrails import merge

NO_MATCH = "I couldn't find an available match that meets your restrictions. Would you like to try another dish?"
WHICH = "Which dish would you like me to change?"
ORDER_ID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")


def restrictions(previous, plan, text):
    fields = plan.model_dump(include=set(Constraints.model_fields))
    # Explicit numeric limits must survive incomplete model extraction.
    limits = re.findall(
        r"(?:under|below|at most|up to|max(?:imum)?(?: budget)?(?: of)?|budget of)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)\b(?!\s*(?:min|minute))",
        text,
        re.IGNORECASE,
    )
    allergies = re.findall(
        r"(?:without|no|allergic to|avoid)\s+(peanut|dairy|egg|gluten|shellfish|soy|tree nut)s?\b",
        text,
        re.IGNORECASE,
    )
    explicit = Constraints(
        max_budget=min((Decimal(x.replace(",", "")) for x in limits), default=None),
        exclude_allergens=[a.lower().replace(" ", "_") for a in allergies],
    )
    return merge(
        merge(Constraints.model_validate(previous or {}), Constraints(**fields)), explicit
    ).model_dump(mode="json", exclude_none=True)


def cart_text(cart):
    if not cart["items"]:
        return "Your cart is empty."
    lines = ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
    return f"Your cart contains {lines}. Total ₹{cart['total']}."


def show_cart(ctx, cart):
    ctx.cart = cart
    ctx.emit("cart.updated", cart)


def prepare(ctx, kind, tool, args, source, *, change=None, checkout=False):
    ctx.draft = {
        "action": {
            "tool": tool,
            "args": args,
            "checkout": checkout,
            "profile_version": ctx.profile_version,
        },
        "summary": {
            "type": kind,
            "amount": source["total"],
            "items": source.get("items", []),
            "cart_revision": source.get("revision"),
            "order_id": source.get("order_id"),
            "change": change,
            "eta_minutes": source.get("eta_minutes"),
            "delivery_address": source.get("delivery_address"),
        },
        "expiry": source.get("expires_at"),
    }
    return {}


async def preview(ctx, cart, rules):
    if not cart["items"]:
        return {"answer": "Your cart is empty. What would you like to order?"}
    try:
        result = await invoke(
            ctx, "preview_order", {"cart_revision": cart["revision"], "constraints": rules}
        )
    except ToolError as exc:
        if exc.code != "BUDGET_APPROVAL_REQUIRED":
            raise
        return prepare(
            ctx,
            "BUDGET_OVERRIDE",
            "approve_budget",
            exc.details,
            {**cart, "total": exc.details["approved_amount"]},
            checkout=True,
        )
    return prepare(
        ctx, "PLACE_ORDER", "place_order", {"confirmation_id": result["confirmation_id"]}, result
    )


async def change_cart(ctx, cart, tool, args, description, checkout, rules):
    args["expected_revision"] = cart["revision"]
    if tool != "remove_from_cart":
        args["constraints"] = rules
    try:
        result = await invoke(ctx, tool, args)
    except ToolError as exc:
        if exc.code != "BUDGET_APPROVAL_REQUIRED":
            raise
        args["budget_approval"] = {
            "cart_revision": exc.details["cart_revision"],
            "approved_amount": exc.details["approved_amount"],
            "approved": True,
        }
        return prepare(
            ctx,
            "BUDGET_OVERRIDE",
            tool,
            args,
            {**cart, "total": exc.details["approved_amount"]},
            change=description,
            checkout=checkout,
        )
    show_cart(ctx, result)
    return await preview(ctx, result, rules) if checkout else {"answer": cart_text(result)}


async def discover(ctx, p, rules, *, restaurant=None):
    # A single term may be extracted twice. For read-only recommendations,
    # try the dish and then the category instead of requiring both to match.
    if (
        p.intent == "recommend"
        and p.dish
        and p.cuisine
        and p.dish.strip().casefold() == p.cuisine.strip().casefold()
    ):
        p = p.model_copy(update={"cuisine": None})
    filters = {**rules, "sort_by": p.sort_by}
    for field, key in [
        ("dish", "dish_name"),
        ("restaurant", "restaurant_name"),
        ("cuisine", "cuisine"),
        ("min_spice", "min_spice"),
    ]:
        if getattr(p, field) is not None:
            filters[key] = getattr(p, field)
    if restaurant:
        restaurants = [{"restaurant_id": restaurant}]
    else:
        restaurants = (await invoke(ctx, "search_restaurants", {**filters, "limit": 3}))["items"]
        # A broad category may have been proposed as a dish. Search by cuisine
        # only for recommendations, preserving every safety and price filter.
        if not restaurants and p.intent == "recommend" and p.dish and not p.cuisine:
            filters["cuisine"] = filters.pop("dish_name")
            page = await invoke(ctx, "search_restaurants", {**filters, "limit": 3})
            restaurants = [
                r
                for r in page["items"]
                if r["cuisine"].casefold().removesuffix("s") == p.dish.casefold().removesuffix("s")
            ]
    if p.intent == "restaurants":
        return restaurants
    dishes = []
    for r in restaurants:
        page = await invoke(
            ctx, "get_menu", {**filters, "restaurant_id": r["restaurant_id"], "limit": 100}
        )
        dishes.extend(d for d in page["items"] if d["is_orderable"])
    key = {
        "price": lambda d: Decimal(d["price"]),
        "eta": lambda d: d["eta_minutes"],
        "rating": lambda d: -Decimal(d["rating"]),
    }[p.sort_by]
    return sorted(dishes, key=key)


def suggestions(options, question=None):
    cards = options[:5]
    if not cards:
        return {"answer": NO_MATCH, "choices": []}
    lines = [
        f"{i}. {d['name']} at {d['restaurant_name']} — ₹{d['price']}, {d['eta_minutes']} min"
        for i, d in enumerate(cards, 1)
    ]
    if question:
        lines.append(question)
    return {"answer": "\n".join(lines), "cards": cards, "choices": cards}


async def edit(ctx, p, cart, rules, previous):
    lines = cart["items"]
    if not lines or (len(lines) > 1 and not p.line) or (p.line and p.line > len(lines)):
        return {"answer": WHICH}
    item = lines[(p.line or 1) - 1]
    args = {"dish_id": item["dish_id"]}
    if p.intent == "quantity":
        if not p.quantity:
            return {"answer": f"How many portions of {item['name']} would you like?"}
        args["quantity"] = p.quantity
        tool = "update_cart_item"
        change = f"Set {item['name']} to {p.quantity}"
    elif p.intent == "remove":
        tool = "remove_from_cart"
        change = f"Remove {item['name']}"
    else:
        restaurant = cart["restaurant_id"]
        filters = dict(rules)
        if p.less_spicy:
            menu = await invoke(ctx, "get_menu", {"restaurant_id": restaurant, "limit": 100})
            original = next((d for d in menu["items"] if d["dish_id"] == item["dish_id"]), None)
            if not original or not original["spice_level"]:
                return {"answer": "I couldn't verify a milder option for that dish."}
            filters["max_spice"] = min(filters.get("max_spice", 5), original["spice_level"] - 1)
        if p.selection and p.selection > len(previous):
            return {"answer": "Which replacement would you like?"}
        if not p.dish and not p.less_spicy and not p.selection:
            return {"answer": "What would you like instead?"}
        options = await discover(ctx, p, filters, restaurant=restaurant)
        options = [d for d in options if d["dish_id"] not in {line["dish_id"] for line in lines}]
        if p.selection:
            ref = previous[p.selection - 1]
            options = [d for d in options if d["dish_id"] == ref["dish_id"]]
        elif p.dish:
            options = [d for d in options if d["name"].casefold() == p.dish.casefold()] or options
        if not options:
            return suggestions([])
        if (
            len(options) > 1
            and not p.less_spicy
            and len({(d["name"], d["price"]) for d in options}) > 1
        ):
            return suggestions(options, "Which replacement would you like?")
        chosen = options[0]
        args["replacement_dish_id"] = chosen["dish_id"]
        tool = "replace_cart_item"
        change = f"Replace {item['name']} with {chosen['name']} × {item['quantity']}"
    return await change_cart(ctx, cart, tool, args, change, False, rules)


def normalize_search(p, text):
    """Resolve ambiguous planner output to read-only discovery or a question."""
    target = re.search(
        r"\b(dishes?|meals?|food|menu|restaurants?|places?|cafes?|venues?|outlets?|shops?)\b",
        text,
    )
    if (
        p.intent == "restaurants"
        and target
        and target[0] in {"dish", "dishes", "meal", "meals", "food", "menu"}
    ):
        # Return menu choices when food is the request's target. A venue-first
        # request such as "restaurants serving vegetarian dishes" stays intact.
        p = p.model_copy(update={"intent": "recommend"})
    if p.intent == "replace" and p.less_spicy:
        descriptive = (
            r"(?:(?:a|an|some|something|anything|another|the)\s+)?"
            r"(?:less\s+spicy|milder|not\s+as\s+spicy|mild)"
            r"(?:\s+(?:dish|food|option|alternative|replacement))?"
        )
        generic = {
            field: None
            for field in ("dish", "cuisine")
            if re.fullmatch(descriptive, (getattr(p, field) or "").strip().casefold())
        }
        # Keep named replacement dishes/cuisines and all safety constraints.
        # The edit service derives a strict spice bound from the current dish.
        p = p.model_copy(update=generic)
    if (
        p.intent == "restaurants"
        and p.dish
        and p.dish.casefold() in text
        and p.quantity
        and not p.restaurant
        and not re.search(r"\b(where|places?|restaurants?|cafes?|outlets?|shops?|who)\b", text)
    ):
        # Serving counts need orderable options. Keep explicit venue queries
        # as restaurant searches, even if they mention party size.
        return p.model_copy(update={"intent": "recommend"})
    if p.intent not in {"recommend", "clarify", "add", "order"} or p.selection:
        return p
    words = set(re.findall(r"\w+", text))
    vague = {
        "a",
        "an",
        "any",
        "anything",
        "can",
        "delicious",
        "eat",
        "food",
        "for",
        "get",
        "good",
        "great",
        "have",
        "i",
        "like",
        "me",
        "nice",
        "please",
        "some",
        "something",
        "tasty",
        "to",
        "want",
        "would",
        "yummy",
    }
    if words and words <= vague:
        return p.model_copy(update={"intent": "clarify"})
    meal = r"\b(breakfast|brunch|lunch|dinner|food|snack|meal)\b"
    if re.search(meal, text):
        # Meal occasions are not literal catalog filters. Don't auto-add an
        # arbitrary dish when removing an overly narrow planner filter.
        generic = {
            field: None
            for field in ("dish", "cuisine")
            if re.fullmatch(meal, (getattr(p, field) or "").strip().casefold())
        }
        if generic:
            return p.model_copy(update={**generic, "intent": "recommend"})
        if (
            p.intent == "clarify"
            and re.search(r"\b(veg|vegetarian|jain|eggetarian|nonveg|allergic|free)\b", text)
            and (p.diet or p.exclude_allergens)
        ):
            return p.model_copy(update={"intent": "recommend"})
    if p.intent == "clarify" and p.dish and p.dish.casefold() in text:
        return p.model_copy(update={"intent": "recommend"})
    return p


async def execute(ctx, state, p):
    text = state["text"].casefold()
    p = normalize_search(p, text)
    intent = p.intent
    rules = state["rules"]
    ordinal = ("first", "second", "third", "fourth", "fifth")[(p.selection or 1) - 1]
    # A request can combine choosing a displayed option with a preview.
    # Only resolve a checkout proposal into an edit with an explicit selection.
    if (
        intent in {"checkout", "add"}
        and p.selection
        and state.get("choices")
        and re.search(r"\b(preview|checkout|check out)\b", text)
        and re.search(
            rf"\b(add|order|buy|take|choose)\s+(the\s+)?({ordinal}|(option|choice)\s*#?{p.selection})\b",
            text,
        )
    ):
        intent = "order"
    # A planner proposal alone does not establish a request to change the cart.
    if intent in {"add", "order", "quantity", "remove", "replace", "checkout", "cancel"}:
        verbs = {
            "add": r"add|put|order|get|take|want|have|go with|choose|pick",
            "order": r"order|add|buy|get|send|take|want|have|go with|choose|pick",
            "quantity": r"make|change|update|set|increase|decrease|double|triple|reduce",
            "remove": r"remove|delete|drop|take out",
            "replace": r"replace|swap|switch|change|instead",
            "checkout": r"order|checkout|check out|preview|purchase|place|proceed|buy",
            "cancel": r"cancel|stop",
        }
        explicit = re.search(r"\b(" + verbs[intent] + r")\b", text)
        selection = p.selection and state.get("choices") and intent in {"add", "order", "replace"}
        if re.search(r"\b(don't|do not|never|don't ever)\s+", text):
            return {"answer": "What would you like me to do with your cart or order?"}
        if not (explicit or selection):
            if intent in {"add", "order"} and p.dish and p.dish.casefold() in text:
                intent = "recommend"
            else:
                return {"answer": "What would you like me to do with your cart or order?"}
    if intent == "clarify":
        return {"answer": "What kind of food or cuisine are you in the mood for?"}
    if intent in {"track", "cancel"}:
        match = ORDER_ID.search(state["text"])
        order_id = str(UUID(match[0])) if match else state.get("order_id")
        if not order_id:
            return {"answer": "What is the order ID?"}
        order = await invoke(ctx, "track_order", {"order_id": order_id})
        if intent == "cancel" and order["can_cancel"]:
            return prepare(ctx, "CANCEL_ORDER", "cancel_order", {"order_id": order_id}, order)
        prefix = "Cancellation is unavailable. " if intent == "cancel" else ""
        return {
            "order_id": order_id,
            "cards": [order],
            "answer": f"{prefix}Order {order_id} is {order['status']}.",
        }
    if intent in {"restaurants", "recommend"}:
        options = await discover(ctx, p.model_copy(update={"intent": intent}), rules)
        if intent == "restaurants":
            return {
                "cards": options,
                "choices": [],
                "answer": ", ".join(d["name"] for d in options) or NO_MATCH,
            }
        return suggestions(options, "Which option would you like?")
    cart = await invoke(ctx, "view_cart", {})
    ctx.cart = cart
    if intent == "cart":
        return {"answer": cart_text(cart)}
    if intent == "checkout":
        return await preview(ctx, cart, rules)
    if intent in {"quantity", "remove", "replace"}:
        return await edit(ctx, p, cart, rules, state.get("choices", []))
    previous = state.get("choices", [])
    if p.selection or (not p.dish and len(previous) == 1):
        index = (p.selection or 1) - 1
        if index >= len(previous):
            return {"answer": "Which dish would you like to add?"}
        ref = previous[index]
        menu = await invoke(
            ctx, "get_menu", {**rules, "restaurant_id": ref["restaurant_id"], "limit": 100}
        )
        options = [d for d in menu["items"] if d["dish_id"] == ref["dish_id"] and d["is_orderable"]]
    elif p.dish:
        options = await discover(ctx, p, rules, restaurant=cart["restaurant_id"])
        options = [d for d in options if d["name"].casefold() == p.dish.casefold()] or options
        if len({(d["name"], d["restaurant_id"], d["price"]) for d in options}) > 1:
            return suggestions(options, "Which option should I add?")
    else:
        return suggestions(await discover(ctx, p, rules), "Which dish should I add?")
    if not options:
        return suggestions([])
    dish = options[0]
    quantity = p.quantity or 1
    return await change_cart(
        ctx,
        cart,
        "add_to_cart",
        {"dish_id": dish["dish_id"], "quantity": quantity},
        f"Add {quantity} × {dish['name']} at ₹{dish['price']} each",
        intent == "order",
        rules,
    )

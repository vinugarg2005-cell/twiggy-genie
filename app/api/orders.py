from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.api.dependencies import Config, CurrentUser, Database
from app.schemas.orders import Consent, OrderView, Pending, Preview, PreviewRequest
from app.services import checkout, orders
from app.services.simulator import utcnow

router = APIRouter(prefix="/api/orders", tags=["Orders"])


def get_clock():
    return utcnow


Clock = Annotated[Callable[[], datetime], Depends(get_clock)]


@router.post("/preview")
def preview(
    data: PreviewRequest, db: Database, user: CurrentUser, config: Config, clock: Clock
) -> Preview:
    result = checkout.preview(db, user.id, data.cart_revision, config, clock)
    db.commit()
    return result


@router.post("/confirm", status_code=201, responses={202: {"model": Pending}})
def confirm(
    data: Consent, response: Response, db: Database, user: CurrentUser, config: Config, clock: Clock
) -> OrderView | Pending:
    result = checkout.place_order(
        db, user.id, data.confirmation_id, config, consent=data.consent, clock=clock
    )
    db.commit()
    if isinstance(result, Pending):
        response.status_code = 202
    return result


@router.post("/confirm-high-value", status_code=201)
def confirm_high(
    data: Consent, db: Database, user: CurrentUser, config: Config, clock: Clock
) -> OrderView:
    result = checkout.place_order(
        db,
        user.id,
        data.confirmation_id,
        config,
        consent=data.consent,
        high_value=True,
        clock=clock,
    )
    db.commit()
    return result


@router.get("")
def history(
    db: Database,
    user: CurrentUser,
    clock: Clock,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[OrderView]:
    return orders.history(db, user.id, limit, offset, clock)


@router.get("/{order_id}")
@router.get("/{order_id}/track")
def track(order_id: UUID, db: Database, user: CurrentUser, clock: Clock) -> OrderView:
    return orders.get_order(db, user.id, order_id, clock=clock)


@router.post("/{order_id}/cancel")
def cancel(order_id: UUID, db: Database, user: CurrentUser, clock: Clock) -> OrderView:
    result = orders.get_order(db, user.id, order_id, cancel=True, clock=clock)
    db.commit()
    return result

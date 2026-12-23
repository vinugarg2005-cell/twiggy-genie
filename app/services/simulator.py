from bisect import bisect_right
from datetime import UTC, datetime

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def utcnow():
    return datetime.now(UTC)


def status_at(order, now):
    if order.cancelled_at is not None or order.status == "CANCELLED":
        return "CANCELLED"
    if not order.simulation_seconds:
        return order.status.upper()
    elapsed = (now - order.created_at).total_seconds()
    return STAGES[bisect_right(order.simulation_seconds, elapsed)]

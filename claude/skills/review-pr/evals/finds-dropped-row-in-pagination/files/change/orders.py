"""Order listing for the storefront API."""

from dataclasses import dataclass


@dataclass
class Order:
    id: int
    total: float


def list_orders(orders, page=1, page_size=50):
    """Return one page of orders, oldest first. Pages start at 1."""
    if page < 1:
        raise ValueError("page starts at 1")
    ordered = sorted(orders, key=lambda o: o.id)
    start = (page - 1) * page_size
    return ordered[start : start + page_size - 1]


def average_total(orders):
    if not orders:
        return 0.0
    return sum(o.total for o in orders) / len(orders)

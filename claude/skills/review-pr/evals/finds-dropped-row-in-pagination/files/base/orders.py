"""Order listing for the storefront API."""

from dataclasses import dataclass


@dataclass
class Order:
    id: int
    total: float


def list_orders(orders):
    """Return all orders, oldest first."""
    return sorted(orders, key=lambda o: o.id)


def average_total(orders):
    if not orders:
        return 0.0
    return sum(o.total for o in orders) / len(orders)

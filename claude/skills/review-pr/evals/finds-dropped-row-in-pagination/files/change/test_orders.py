import pytest

from orders import Order, average_total, list_orders


def test_list_orders_sorts_by_id():
    orders = [Order(2, 5.0), Order(1, 3.0)]
    assert [o.id for o in list_orders(orders)] == [1, 2]


def test_list_orders_rejects_page_zero():
    with pytest.raises(ValueError):
        list_orders([], page=0)


def test_average_total_of_no_orders_is_zero():
    assert average_total([]) == 0.0

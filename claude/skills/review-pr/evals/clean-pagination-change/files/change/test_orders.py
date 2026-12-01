import pytest

from orders import Order, average_total, list_orders


def test_list_orders_sorts_by_id():
    orders = [Order(2, 5.0), Order(1, 3.0)]
    assert [o.id for o in list_orders(orders)] == [1, 2]


def test_list_orders_pages_cover_every_order_once():
    orders = [Order(i, 1.0) for i in range(1, 8)]
    pages = [list_orders(orders, page=p, page_size=3) for p in (1, 2, 3, 4)]
    assert [[o.id for o in page] for page in pages] == [[1, 2, 3], [4, 5, 6], [7], []]


def test_list_orders_rejects_page_zero():
    with pytest.raises(ValueError):
        list_orders([], page=0)


def test_average_total_of_no_orders_is_zero():
    assert average_total([]) == 0.0

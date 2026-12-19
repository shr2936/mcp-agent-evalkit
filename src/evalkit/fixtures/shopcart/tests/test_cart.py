import pytest

from shopcart.cart import Cart


def test_subtotal_accumulates():
    cart = Cart()
    cart.add("apple", 50, 2)
    cart.add("apple", 50, 1)
    cart.add("pear", 75)
    assert cart.subtotal() == 225


def test_remove():
    cart = Cart()
    cart.add("apple", 50)
    cart.remove("apple")
    cart.remove("missing")
    assert cart.subtotal() == 0


def test_quantity_limit():
    cart = Cart()
    cart.add("apple", 50, 20)
    with pytest.raises(ValueError):
        cart.add("apple", 50, 1)


def test_total_includes_tax_and_shipping():
    cart = Cart()
    cart.add("book", 1000)
    assert cart.total() == 1000 + 80 + 599

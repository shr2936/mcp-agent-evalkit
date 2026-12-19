import pytest

from shopcart.inventory import Inventory, OutOfStock


def test_reserve_reduces_stock():
    inventory = Inventory({"apple": 3})
    inventory.reserve("apple", 3)
    assert inventory.available("apple") == 0


def test_reserve_too_many():
    with pytest.raises(OutOfStock):
        Inventory({"apple": 1}).reserve("apple", 2)


def test_restock():
    inventory = Inventory()
    inventory.restock("pear", 2)
    inventory.restock("pear", 2)
    assert inventory.available("pear") == 4

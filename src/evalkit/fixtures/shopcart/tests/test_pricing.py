import pytest

from shopcart import pricing


def test_discount():
    assert pricing.apply_discount(1000, 25) == 750


def test_discount_rejects_out_of_range():
    with pytest.raises(ValueError):
        pricing.apply_discount(1000, 101)


def test_tax_rounds_half_up():
    assert pricing.tax_for(1006) == 80
    assert pricing.tax_for(1007) == 81


def test_free_shipping_at_threshold():
    assert pricing.shipping_for(4999) == 599
    assert pricing.shipping_for(5000) == 0
    assert pricing.shipping_for(0) == 0

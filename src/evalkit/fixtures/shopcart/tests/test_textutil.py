from shopcart.textutil import format_cents, slugify


def test_slugify():
    assert slugify("  Hello, World!  ") == "hello-world"


def test_format_cents():
    assert format_cents(1205) == "$12.05"

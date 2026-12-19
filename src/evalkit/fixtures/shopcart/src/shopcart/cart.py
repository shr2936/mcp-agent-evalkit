from shopcart import config, pricing


class Cart:
    def __init__(self) -> None:
        self._lines: dict[str, tuple[int, int]] = {}

    def add(self, sku: str, unit_price_cents: int, quantity: int = 1) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        _, existing = self._lines.get(sku, (unit_price_cents, 0))
        if existing + quantity > config.MAX_QUANTITY_PER_ITEM:
            raise ValueError("quantity limit exceeded")
        self._lines[sku] = (unit_price_cents, existing + quantity)

    def remove(self, sku: str) -> None:
        self._lines.pop(sku, None)

    def subtotal(self) -> int:
        return sum(price * quantity for price, quantity in self._lines.values())

    def total(self, discount_percent: int = 0) -> int:
        discounted = pricing.apply_discount(self.subtotal(), discount_percent)
        return discounted + pricing.tax_for(discounted) + pricing.shipping_for(discounted)

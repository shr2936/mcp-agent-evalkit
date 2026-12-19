from shopcart import config


def apply_discount(amount_cents: int, percent: int) -> int:
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return amount_cents - amount_cents * percent // 100


def tax_for(amount_cents: int) -> int:
    return (amount_cents * config.TAX_RATE_PERCENT + 50) // 100


def shipping_for(subtotal_cents: int) -> int:
    if subtotal_cents == 0 or subtotal_cents >= config.FREE_SHIPPING_THRESHOLD_CENTS:
        return 0
    return config.SHIPPING_FEE_CENTS

import re


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def format_cents(amount_cents: int) -> str:
    return f"${amount_cents // 100}.{amount_cents % 100:02d}"

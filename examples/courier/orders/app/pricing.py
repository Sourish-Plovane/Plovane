"""Basket pricing: items, delivery fee by distance, promo codes, tax."""

TAX_RATE = 0.08
BASE_FEE = 1.99
PER_KM = 0.45
PROMOS = {"WELCOME10": ("percent", 10), "FREESHIP": ("free_delivery", 0)}


def delivery_fee(distance_km: float) -> float:
    """Base fee plus a per-kilometre charge, capped at 9.99."""
    return round(min(BASE_FEE + PER_KM * max(0.0, distance_km), 9.99), 2)


def quote(items: list[dict], promo: str | None, distance_km: float) -> dict:
    """The price of a basket: subtotal, discount, delivery, tax and total."""
    subtotal = sum(i["price"] * i.get("qty", 1) for i in items)
    fee = delivery_fee(distance_km)
    discount = 0.0
    kind, amount = PROMOS.get((promo or "").upper(), (None, 0))
    if kind == "percent":
        discount = round(subtotal * amount / 100, 2)
    elif kind == "free_delivery":
        fee = 0.0
    tax = round((subtotal - discount) * TAX_RATE, 2)
    return {"subtotal": subtotal, "discount": discount, "delivery": fee, "tax": tax,
            "total": round(subtotal - discount + fee + tax, 2)}

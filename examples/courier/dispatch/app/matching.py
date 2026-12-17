"""Choosing a courier: closest first, then fewest deliveries today, then best rating."""

import math


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance in km between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def best_courier(couriers: list[dict], address: dict) -> dict:
    """The courier who should take this order; raises when nobody is free."""
    if not couriers:
        raise LookupError("no courier is free")
    target = (address["lat"], address["lon"])
    return min(couriers, key=lambda c: (round(haversine_km(c["location"], target), 1),
                                         c.get("today", 0), -c.get("rating", 5.0)))

"""Route planning between courier, restaurant and customer."""

from app.matching import haversine_km

CITY_FACTOR = 1.35  # streets are longer than straight lines


def plan_route(start: tuple[float, float], address: dict) -> dict:
    stops = [(address["restaurant_lat"], address["restaurant_lon"]), (address["lat"], address["lon"])]
    km, here = 0.0, start
    for stop in stops:
        km += haversine_km(here, stop) * CITY_FACTOR
        here = stop
    return {"km": round(km, 2), "stops": stops}

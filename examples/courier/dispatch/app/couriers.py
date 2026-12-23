"""Live courier positions and assignments, kept in Redis."""

import json

import redis


class CourierPool:
    def __init__(self, url: str):
        self.r = redis.Redis.from_url(url, decode_responses=True)

    def available(self) -> list[dict]:
        return [json.loads(v) for v in self.r.hgetall("couriers:free").values()]

    def assign(self, courier_id: str, order_id: str) -> None:
        self.r.hdel("couriers:free", courier_id)
        self.r.hset("assignments", order_id, courier_id)

    def where_is(self, order_id: str) -> dict:
        courier_id = self.r.hget("assignments", order_id)
        if courier_id is None:
            return {"order_id": order_id, "status": "waiting for a courier"}
        return {"order_id": order_id, "courier": courier_id, "location": json.loads(self.r.get(f"pos:{courier_id}") or "null")}

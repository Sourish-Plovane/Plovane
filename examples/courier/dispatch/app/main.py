"""Dispatch: hears new orders, picks the best courier, plans the route and reports progress."""

import json
import os

import httpx
from fastapi import FastAPI
from kafka import KafkaConsumer

from app.matching import best_courier
from app.routing import plan_route
from app.couriers import CourierPool

app = FastAPI(title="dispatch")
pool = CourierPool(os.environ.get("REDIS_URL", "redis://redis:6379"))
ORDERS = os.environ.get("ORDERS_URL", "http://orders:8001")
ETA = os.environ.get("ETA_URL", "http://eta:8005")


def handle_new_order(event: dict) -> dict:
    """Assign a courier to an order and tell orders it is on its way."""
    courier = best_courier(pool.available(), event["address"])
    route = plan_route(courier["location"], event["address"])
    eta = httpx.get(f"{ETA}/predict", params={"km": route["km"], "stops": len(route["stops"])}).json()
    pool.assign(courier["id"], event["order_id"])
    httpx.post(f"{ORDERS}/orders/{event['order_id']}/status", json={"status": "assigned"})
    return {"courier": courier["id"], "route": route, "eta_minutes": eta["minutes"]}


@app.get("/track/{order_id}")
def track(order_id: str):
    return pool.where_is(order_id)


def consume_forever() -> None:
    consumer = KafkaConsumer("order.created", bootstrap_servers=os.environ.get("KAFKA", "kafka:9092"),
                             value_deserializer=lambda b: json.loads(b))
    for message in consumer:
        handle_new_order(message.value)

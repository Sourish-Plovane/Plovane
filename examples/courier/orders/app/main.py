"""Orders service: create, price and track orders; every change goes out as an event."""

from fastapi import FastAPI, Header, HTTPException

from app import db, events, pricing

app = FastAPI(title="orders")


@app.post("/orders")
def create_order(body: dict, x_user: str = Header("null")):
    """Price the basket, store the order and announce it to dispatch and notifications."""
    if not body.get("items"):
        raise HTTPException(400, "an order needs at least one item")
    quote = pricing.quote(body["items"], body.get("promo"), body.get("distance_km", 3.0))
    order = db.insert_order(customer=x_user, items=body["items"], total=quote["total"], address=body["address"])
    events.publish("order.created", {"order_id": order["id"], "address": body["address"], "total": quote["total"]})
    return {**order, "quote": quote}


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    order = db.get_order(order_id)
    if order is None:
        raise HTTPException(404, "no such order")
    return order


@app.post("/orders/{order_id}/status")
def set_status(order_id: str, body: dict):
    """Called by dispatch as the courier moves: picked_up, delivered, cancelled."""
    order = db.update_status(order_id, body["status"])
    events.publish(f"order.{body['status']}", {"order_id": order_id})
    return order

"""Postgres access for orders."""

import os
import uuid

import psycopg

DSN = os.environ.get("DATABASE_URL", "postgresql://courier@postgres/courier")


def connect():
    return psycopg.connect(DSN, autocommit=True)


def insert_order(customer: str, items: list, total: float, address: str) -> dict:
    order_id = uuid.uuid4().hex[:12]
    with connect() as conn:
        conn.execute("INSERT INTO orders (id, customer, items, total, address, status) VALUES (%s, %s, %s, %s, %s, 'placed')",
                     (order_id, customer, psycopg.types.json.Jsonb(items), total, address))
    return {"id": order_id, "status": "placed", "total": total}


def get_order(order_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT id, status, total, address FROM orders WHERE id = %s", (order_id,)).fetchone()
    return dict(zip(("id", "status", "total", "address"), row)) if row else None


def update_status(order_id: str, status: str) -> dict:
    with connect() as conn:
        conn.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))
    return {"id": order_id, "status": status}

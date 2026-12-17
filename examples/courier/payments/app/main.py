"""Payments: charge and refund through the card provider, never twice for the same key."""

from fastapi import FastAPI, Header, HTTPException

from app.provider import CardProvider, ProviderError
from app.idempotency import IdempotencyStore

app = FastAPI(title="payments")
provider = CardProvider()
seen = IdempotencyStore()


@app.post("/charge")
def charge(body: dict, idempotency_key: str = Header(...)):
    """Charge an order's total; a retried request with the same key gets the first answer back."""
    earlier = seen.get(idempotency_key)
    if earlier is not None:
        return earlier
    try:
        receipt = provider.charge(body["card_token"], body["amount_cents"], body["order_id"])
    except ProviderError as err:
        raise HTTPException(402, str(err))
    seen.put(idempotency_key, receipt)
    return receipt


@app.post("/refund")
def refund(body: dict):
    return provider.refund(body["charge_id"], body.get("amount_cents"))

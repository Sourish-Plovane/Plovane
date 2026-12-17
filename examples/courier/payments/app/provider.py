"""The card provider's HTTP API, with retries on its 5xx answers."""

import os
import random
import time

import httpx

API = os.environ.get("CARD_API", "https://api.cards.example/v1")
KEY = os.environ.get("CARD_KEY", "")


class ProviderError(Exception):
    pass


class CardProvider:
    def _post(self, path: str, body: dict, attempts: int = 4) -> dict:
        for attempt in range(attempts):
            reply = httpx.post(f"{API}{path}", json=body, headers={"authorization": f"Bearer {KEY}"}, timeout=10)
            if reply.status_code < 500:
                break
            time.sleep(min(8, 0.5 * 2 ** attempt) + random.random() / 4)
        if reply.status_code >= 400:
            raise ProviderError(reply.json().get("message", "card declined"))
        return reply.json()

    def charge(self, card_token: str, amount_cents: int, order_id: str) -> dict:
        return self._post("/charges", {"source": card_token, "amount": amount_cents, "metadata": {"order": order_id}})

    def refund(self, charge_id: str, amount_cents: int | None = None) -> dict:
        return self._post("/refunds", {"charge": charge_id, **({"amount": amount_cents} if amount_cents else {})})

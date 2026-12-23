// The web app's calls to the gateway.
const BASE = import.meta.env.VITE_API || "http://localhost:8080";

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("token");
  const reply = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}), ...init.headers },
  });
  if (!reply.ok) throw new Error((await reply.json()).error || reply.statusText);
  return reply.json();
}

export const placeOrder = (items: { id: string; price: number; qty: number }[], address: object, promo?: string) =>
  call<{ id: string; quote: { total: number } }>("/orders", { method: "POST", body: JSON.stringify({ items, address, promo }) });

export const trackOrder = (id: string) => call<{ status: string; location?: [number, number] }>(`/orders/${id}/track`);

export const pay = (orderId: string, cardToken: string, amountCents: number) =>
  call("/payments/charge", { method: "POST", headers: { "idempotency-key": `pay-${orderId}` },
    body: JSON.stringify({ order_id: orderId, card_token: cardToken, amount_cents: amountCents }) });

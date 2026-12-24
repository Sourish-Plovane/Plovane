import { useState } from "react";
import { placeOrder, pay } from "../api";

type Item = { id: string; name: string; price: number; qty: number };

// The basket, a promo code box and the pay button.
export function Checkout({ items, address, cardToken, onPlaced }: { items: Item[]; address: object; cardToken: string; onPlaced: (id: string) => void }) {
  const [promo, setPromo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const subtotal = items.reduce((sum, i) => sum + i.price * i.qty, 0);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const order = await placeOrder(items, address, promo || undefined);
      await pay(order.id, cardToken, Math.round(order.quote.total * 100));
      onPlaced(order.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <ul>{items.map(i => <li key={i.id}>{i.qty} × {i.name} — ${(i.price * i.qty).toFixed(2)}</li>)}</ul>
      <p>Subtotal ${subtotal.toFixed(2)}</p>
      <input value={promo} onChange={e => setPromo(e.target.value)} placeholder="Promo code" />
      {error && <p role="alert">{error}</p>}
      <button disabled={busy || !items.length} onClick={submit}>{busy ? "Placing…" : "Place order"}</button>
    </section>
  );
}

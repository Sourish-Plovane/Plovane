import { useEffect, useState } from "react";
import { trackOrder } from "../api";

// Live order tracking: asks dispatch where the courier is every 5 seconds.
export function Tracking({ orderId }: { orderId: string }) {
  const [where, setWhere] = useState<{ status: string; location?: [number, number] } | null>(null);
  useEffect(() => {
    let alive = true;
    const tick = async () => { const w = await trackOrder(orderId); if (alive) setWhere(w); };
    tick();
    const timer = setInterval(tick, 5000);
    return () => { alive = false; clearInterval(timer); };
  }, [orderId]);
  if (!where) return <p>Finding your order…</p>;
  return <p>{where.status}{where.location ? ` — courier at ${where.location.join(", ")}` : ""}</p>;
}

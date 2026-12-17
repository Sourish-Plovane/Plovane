const MESSAGES: Record<string, (e: any) => string> = {
  "order.created": e => `We got your order (${e.total?.toFixed?.(2) ?? ""}). Finding a courier…`,
  "order.assigned": e => `A courier is on the way. About ${e.eta_minutes ?? "?"} minutes.`,
  "order.picked_up": () => "Your food is on its way!",
  "order.delivered": () => "Delivered. Enjoy your meal!",
  "order.cancelled": () => "Your order was cancelled. You have not been charged.",
};

// The message a customer gets for an order event.
export function render(topic: string, event: any): string {
  return (MESSAGES[topic] || (() => "Your order changed."))(event);
}

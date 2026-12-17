import { Request, Response } from "express";

const SERVICES: Record<string, string> = {
  orders: process.env.ORDERS_URL || "http://orders:8001",
  dispatch: process.env.DISPATCH_URL || "http://dispatch:8002",
  payments: process.env.PAYMENTS_URL || "http://payments:8003",
  eta: process.env.ETA_URL || "http://eta:8005",
};

// Sends the request on to a service and copies its answer back, with a 5 second timeout.
export async function forward(service: string, method: string, path: string, req: Request, res: Response) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const reply = await fetch(`${SERVICES[service]}${path}`, {
      method,
      headers: { "content-type": "application/json", "x-user": JSON.stringify((req as any).user || null) },
      body: method === "GET" ? undefined : JSON.stringify(req.body),
      signal: controller.signal,
    });
    res.status(reply.status).send(await reply.text());
  } catch (err) {
    res.status(502).json({ error: `${service} did not answer` });
  } finally {
    clearTimeout(timer);
  }
}

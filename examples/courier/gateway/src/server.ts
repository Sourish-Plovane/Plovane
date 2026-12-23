import express, { Request, Response, NextFunction } from "express";
import { verifyToken } from "./auth";
import { RateLimiter } from "./rateLimit";
import { forward } from "./proxy";

const app = express();
const limiter = new RateLimiter(120, 60_000);

// Rejects requests without a valid bearer token.
function requireUser(req: Request, res: Response, next: NextFunction) {
  const header = req.header("authorization") || "";
  const user = verifyToken(header.replace(/^Bearer /, ""));
  if (!user) return res.status(401).json({ error: "sign in first" });
  (req as any).user = user;
  next();
}

// Allows at most 120 requests a minute per user.
function rateLimit(req: Request, res: Response, next: NextFunction) {
  const key = (req as any).user?.id || req.ip;
  if (!limiter.allow(key)) return res.status(429).json({ error: "slow down" });
  next();
}

app.use(express.json());
app.post("/orders", requireUser, rateLimit, (req, res) => forward("orders", "POST", "/orders", req, res));
app.get("/orders/:id", requireUser, (req, res) => forward("orders", "GET", `/orders/${req.params.id}`, req, res));
app.get("/orders/:id/track", requireUser, (req, res) => forward("dispatch", "GET", `/track/${req.params.id}`, req, res));
app.post("/payments/charge", requireUser, rateLimit, (req, res) => forward("payments", "POST", "/charge", req, res));
app.get("/eta", (req, res) => forward("eta", "GET", `/predict?${new URLSearchParams(req.query as any)}`, req, res));

app.listen(8080, () => console.log("gateway on :8080"));

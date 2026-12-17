import { createHmac, timingSafeEqual } from "crypto";

export interface User { id: string; role: "customer" | "courier" | "admin" }

const SECRET = process.env.JWT_SECRET || "dev-secret";

// Signs a user into a compact token: base64url(payload).signature
export function signToken(user: User, ttlSeconds = 3600): string {
  const payload = Buffer.from(JSON.stringify({ ...user, exp: Date.now() / 1000 + ttlSeconds })).toString("base64url");
  const sig = createHmac("sha256", SECRET).update(payload).digest("base64url");
  return `${payload}.${sig}`;
}

// Returns the user a token was signed for, or null when it is forged or expired.
export function verifyToken(token: string): User | null {
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const expected = createHmac("sha256", SECRET).update(payload).digest("base64url");
  if (expected.length !== sig.length || !timingSafeEqual(Buffer.from(expected), Buffer.from(sig))) return null;
  const data = JSON.parse(Buffer.from(payload, "base64url").toString());
  return data.exp > Date.now() / 1000 ? { id: data.id, role: data.role } : null;
}

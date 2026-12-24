// Small API client: overloads, arrow functions in objects, multi-line signatures.
import type { Agent } from "http";

export interface Options {
  base: string;
  retries?: number;
  onError?: (err: Error) => void;
}

export function get(url: string): Promise<string>;
export function get(url: string, raw: true): Promise<Buffer>;
export function get(url: string, raw?: boolean): Promise<string | Buffer> {
  return fetch(url).then((r) => (raw ? r.arrayBuffer().then(Buffer.from) : r.text()));
}

export const handlers = {
  json: (text: string) => JSON.parse(text),
  text: (text: string): string => {
    return text.trim();
  },
  async binary(data: ArrayBuffer) {
    return new Uint8Array(data);
  },
};

export class Client {
  private agent?: Agent;

  constructor(private readonly options: Options) {}

  @logged
  async request<T>(
    method: "GET" | "POST",
    path: string,
    body?: unknown,
  ): Promise<T> {
    const res = await fetch(this.options.base + path, { method, body: JSON.stringify(body) });
    return (await res.json()) as T;
  }

  retry = async <T>(fn: () => Promise<T>): Promise<T> => {
    for (let i = 0; i < (this.options.retries ?? 3); i++) {
      try {
        return await fn();
      } catch {}
    }
    return fn();
  };

  static create(base: string): Client {
    return new Client({ base });
  }
}

function logged(target: unknown, key: string, desc: PropertyDescriptor): PropertyDescriptor {
  return desc;
}

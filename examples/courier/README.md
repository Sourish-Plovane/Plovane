# Courier — a food-delivery platform (Plovane demo project)

A deliberately busy project to show what a Plovane whiteboard can hold: seven
services in three languages, three data stores, a GPU-trained model, and a
web app, mapped by `whiteboard.plo` and the files it links.

| Part | Language | What it does |
|---|---|---|
| `gateway/` | TypeScript | Public API: auth, rate limiting, routes to the services |
| `orders/` | Python | Orders: create, price, track; publishes order events |
| `dispatch/` | Python | Matches orders to couriers and plans routes |
| `payments/` | Python | Charges cards through a provider, refunds, idempotency |
| `notifications/` | TypeScript | Push, SMS and email when an order changes |
| `ml/eta/` | Python | Trains and serves the delivery-time (ETA) model |
| `web/` | TypeScript (React) | Customer app: menu, checkout, live tracking |
| `infra/` | YAML | Postgres, Redis, Kafka and the services in docker compose |

Open it in Plovane and run `/plo run --file whiteboard.plo`, or pick a setup
from the view menu: *On call*, *Payments review*, *ML training* or *New engineer*.

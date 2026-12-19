# Observability Hackathon 2026 - Track 3 Starter Kit

## Mumbai Local Tracker: end-to-end observability for ticketing and payments

This repository is a working **Mumbai Local ticketing and payment system** (5 FastAPI microservices and MySQL) next to an
**Grafana observability stack** (Grafana, Loki, Tempo, Prometheus and an OpenTelemetry Collector).

**Read [`PROBLEM_STATEMENT.md`](PROBLEM_STATEMENT.md) first.** It describes the task, the mandatory deliverables and the judging criteria.
This README only explains how to run the stack.

The services export OpenTelemetry signals. Grafana provisions two dashboards, five alert rules and two Scenes apps: the Monsoon Signals operations console and the [Mumbai Local Management](https://snippet-heading-gallon.ngrok-free.dev/a/monsoon-management-app/overview) view (revenue, estimated losses and a make-or-buy model for payment-gateway downtime; every assumption is listed and editable on the page).
Keep the `/api/v1/*` contracts ([`docs/shared-contracts.md`](docs/shared-contracts.md)) and the business rules BR1-BR4
([`docs/business-rules.md`](docs/business-rules.md)) working while you build on top.

---

## Mumbai Local operations console

From this checkout, start the stack with `docker compose up -d --build`. The Grafana image builds and installs the plugin, and Compose starts the internal scenario runner. The first build needs access to npm and the configured container registries.

Open [Mumbai Local operations](https://snippet-heading-gallon.ngrok-free.dev/a/monsoon-commuter-app/overview). For a remote deployment, use its Grafana hostname and the same path. The existing Compose configuration grants anonymous Admin access for the local hackathon demo. Anyone who can reach this configuration can run scenarios.

1. Open **Overview**. Allow about a minute after startup for baseline samples. The three headline panels use rolling five-minute windows. A missing sample is shown separately from zero.
2. In **Simulation**, choose **Paid without a ticket**, select a line and run it. The runner holds one available seat, releases that same hold through Seat, then pays through Booking. An approved charge followed by a rejected seat confirmation triggers the application's real refund-required path. The receipt shows the actual fare and booking ID. Successful normal and double-tap runs consume one demo seat each.
3. Open the booking's **Tempo** trace and **Loki** logs from the receipt. Allow time for export and the collector’s 12-second tail-sampling decision. Routine successful traces may be sampled out.
4. Open **Alerts** to see the state Grafana evaluated. Prometheus scrapes every 15 seconds and the refund rule evaluates every 30 seconds. The other rules have volume and duration guards.
5. Open **Story diagram** and select **Refund required** to show the service path and its most recent verified run. Run **Double tap** to demonstrate a replay with the same payment ID.

The runner keeps the last 15 runs in memory and serializes experiments. Restarting it clears the receipts. Grafana's linked telemetry follows the stack's retention settings. If the app fails to load, check `docker compose logs --tail=100 grafana scenario-runner`.

## Services and ports

| Service | Port | Local URL | ngrok URL | Database |
|---|---|---|---|---|
| Grafana (dashboards, alerts, apps) | 3000 | http://localhost:3000 | https://snippet-heading-gallon.ngrok-free.dev | none |
| frontend (commuter UI) | 8080 | http://localhost:8080 | not exposed | none |
| booking-service | 8001 | http://localhost:8001/docs | not exposed | booking_db |
| seat-service | 8002 | http://localhost:8002/docs | not exposed | seat_db |
| payment-service | 8003 | http://localhost:8003/docs | not exposed | payment_db |
| notification-service | 8004 | http://localhost:8004/docs | not exposed | notification_db |
| mock-gateway (payment provider) | 8005 | http://localhost:8005/docs | not exposed | none |

Only Grafana is tunnelled through ngrok. The free ngrok address changes whenever the tunnel restarts.

| Observability | Port |
|---|---|
| Grafana (anonymous local access) | 3000 |
| Prometheus | 9090 |
| Tempo | 3200 |
| Loki | 3100 |
| OTel Collector (OTLP gRPC / HTTP) | 4317 / 4318 |

Flow of a booking: `booking-service -> seat-service (DB) -> payment-service -> mock-gateway`, then `-> notification-service`.

## Bug and weakness checks

Each check was run on 19 Dec 2026 against the local stack. Checks used the commuter frontend and Grafana in Chrome, `scripts/rush_hour_sim.py`, and the mock-gateway modes (`POST localhost:8005/admin/mode`). ✅ means the check was run and the behaviour showed up in the app and in Grafana as described. An empty cell means it did not fully show up.

| ID | Bug or weakness | Severity | Status | Check performed |
|---|---|---|---|---|
| BUG-01 | Payment successful but ticket not issued | Critical | Confirmed design gap | ✅ |
| BUG-02 | Payment recovery blocked after hold expiry | Critical | Static code finding | ✅ |
| BUG-03 | Booking confirmation failure after seat purchase | High | Static code finding | ✅ |
| BUG-04 | Sensitive information in application logs | High | Partial confirmation | ✅ |
| BUG-05 | Health endpoint reports UP without checking database | Medium | Confirmed | ✅ |
| BUG-06 | Notification delivery failures | High | Documented gap | ✅ |
| BUG-07 | Concurrent payment and expiry conflicts | High | Requires concurrency testing | ✅ |
| BUG-08 | Duplicate payment after an ambiguous gateway failure | Critical | Requires verification | ✅ |
| BUG-09 | Rush-hour traffic causes increased latency, request timeouts and booking failures | High | Requires load testing | |
| BUG-10 | Mock payment gateway failures, delayed responses and inconsistent payment outcomes | Critical | Requires gateway failure testing | ✅ |

What each check showed:

- **BUG-01.** Operations console, Simulation, **Paid without a ticket** (Central). The receipt read "₹35 requires refund", `refund_required_inr_total` rose by 35 for central, and the *Paid without ticket* alert fired.
- **BUG-02.** Frontend, gateway `down`: pay returned 503 `PAYMENT_GATEWAY_UNAVAILABLE` and the booking stayed HELD. After the 30-second hold, the retry returned 409 `HOLD_EXPIRED`. Loki for the booking shows "payment failed; booking stays HELD", then "booking expired".
- **BUG-03.** Frontend, seat-service paused during pay: 503 `SEAT_SERVICE_UNAVAILABLE` after 3.1 s. Loki shows "payment taken but Seat unavailable; retry with the same key". A same-key retry confirmed it without a second charge.
- **BUG-04.** `GET /api/v1/bookings/<email>`: Loki and Tempo hold only `[REDACTED_EMAIL]`. The 404 response body and the container's stdout access log still show the raw address.
- **BUG-05.** MySQL stopped: seat-service `/health` still returned `{"status":"UP"}`. Seat reads hung and `POST /bookings` returned 503 `SEAT_SERVICE_UNAVAILABLE`. The dashboard logged "call to seat timed out after 3.0s".
- **BUG-06.** Frontend bookings came back CONFIRMED with HTTP 200 while Loki logged "notification answered 503; booking unaffected". The *Notification drops* panel reached 100%.
- **BUG-07.** Gateway `limbo` (3.5 s); pay clicked with 2 seconds of hold left. The result was 409 `HOLD_EXPIRED` after 3.65 s. Loki shows "payment approved" followed by "REFUND_REQUIRED: paid but seats could not be confirmed (HOLD_EXPIRED)".
- **BUG-08.** Gateway `slow`: pay returned 503 after 5.0 s. A same-key retry after recovery returned 200 CONFIRMED. Loki for mock-gateway shows two "charge requested" lines for the same booking, one in mode `slow` and one in mode `ok`.
- **BUG-09.** Rush mode at 15 req/s for 75 s, then 40 req/s for 30 s. Of 1,037 and 1,332 booking attempts, 1,023 and 1,319 were rejected with 409 `SEAT_UNAVAILABLE`, and the *High seat-hold expiry* alert fired. p95 stayed under 1 s with no 5xx or timeouts. The seat inventory was sold out, so most requests ended early, and the latency and timeout part did not show up at this load.
- **BUG-10.** `down`: four payments failed in 0.1 s. `slow`: three payments returned 503 at 5 s and the bookings were cancelled. Tempo still shows the gateway's `/charge` spans for those payments lasting 10 s and returning 200 (approved). The dashboard showed 69.6% gateway success, error-budget burn 30.4 and p95 10 s. The gateway latency alert went to Pending. A longer `mystery` run fired the SLO burn and latency alerts.

## Quick start

Requirements: Docker Desktop (running), designed for 8-16 GB laptops. Python 3.11+ is needed only for the helper scripts.

```
cp .env.example .env            # Windows cmd: copy .env.example .env
docker compose up --build -d
docker compose ps               # wait until the services are healthy (a few minutes the first time)
```

Open the **commuter storefront** at http://localhost:8080 to pick a corridor, hold slots, pay/retry, and inspect notification records and `X-Correlation-Id` headers. Open **Grafana** at https://snippet-heading-gallon.ngrok-free.dev (shared demo link; locally it is http://localhost:3000). It is provisioned with the Prometheus, Tempo and Loki datasources, the dashboards, alert rules and both apps.

Try one booking (Mac/Linux/Git Bash), or use the API docs pages above:
```
curl http://localhost:8002/api/v1/events/2/seats
curl -X POST http://localhost:8001/api/v1/bookings -H "Content-Type: application/json" \
  -d '{"eventId":2,"seats":["C010"],"customerEmail":"demo@example.com"}'
curl -X POST http://localhost:8001/api/v1/bookings/<bookingId>/pay -H "Idempotency-Key: demo-1"
```

## Mumbai Local seed data (INR)

| Event | Corridor | Seats |
|---|---|---|
| 1 | Western Line: Churchgate - Virar | `W001..W300` (plus `A1..A5`, `B1..B5`) |
| 2 | Central Line: CSMT - Kalyan | `C001..C300` |
| 3 | Harbour Line: CSMT - Panvel | `H001..H300` |

Default fare: `SEAT_PRICE=35.00` (INR), set in `.env`.

## Generate traffic

```
pip install httpx
python scripts/rush_hour_sim.py --mode steady --rps 2
python scripts/rush_hour_sim.py --mode rush   --rps 5
python scripts/rush_hour_sim.py --mode chaos  --rps 8 --duration 120
```

The simulator mixes valid bookings and payments, contended seat bookings (`409 SEAT_UNAVAILABLE`), duplicate "second tap" retries
(`409` / `422` / idempotent replays) and payments on expired holds (`409 HOLD_EXPIRED`), and prints a summary at the end.

## Reset the database

Wipes all bookings, payments and seat state and re-seeds:

```
docker compose down -v
docker compose up --build -d
```

## Tests

Each service has its own `app` package, so run tests from inside the service folder:

```
cd services/mock-gateway && pip install -r requirements.txt && pytest
```

Repeat for `seat-service`, `payment-service`, `booking-service` and `notification-service`.
The notification tests need a database: set `DB_URL=sqlite:///notif_test.db` first (`export` on Mac/Linux, `set` on Windows cmd).

With the stack running, check the baseline business rules end to end:
```
python scripts/e2e_booking_flow.py --event 2 --seats C001,C002,C003,C004,C005
```
It needs five free seats, so use other seats or reset if you see "already sold".

## Troubleshooting

| Problem | Fix |
|---|---|
| `failed to connect to the docker API` | Docker Desktop isn't running. Start it and wait until the engine is running |
| Requests time out or everything is slow | Give Docker Desktop more memory, close other heavy apps, or temporarily stop the monitoring containers: `docker compose stop grafana loki tempo prometheus otel-collector` |
| `409 ... already sold` | Those seats were used by earlier runs. Use other seats or reset the database |
| A service is unhealthy | `docker compose logs <service-name> --tail 50` |

## Repository layout

```
docker-compose.yml     the whole stack
.env.example           copy to .env
PROBLEM_STATEMENT.md   task and judging criteria
docs/                  API contracts and business rules BR1-BR4
services/              frontend, booking, seat, payment, notification, mock-gateway
observability/         Collector, Prometheus, Tempo and Grafana datasource config
scripts/               rush_hour_sim.py, e2e_booking_flow.py
```

## Ground Rules for Participants

- **Work locally or in your own private copy/fork.** Do **not** push dashboards, instrumentation solutions, or pull requests back to this starter repository.
- *(If local Docker hits a TLS proxy during build, run `DOCKER_BUILDKIT=0 docker compose build`.)*

All passwords in this repo are fake and local only. See [`ACKNOWLEDGMENTS.md`](ACKNOWLEDGMENTS.md).

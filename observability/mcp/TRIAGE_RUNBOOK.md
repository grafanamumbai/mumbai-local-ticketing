# Mystery-chaos triage with mcp-grafana

How to answer the four judging questions (**root cause, failing hop, affected bookingId, ₹ impact**) using only the Grafana MCP tools.

## 1. Setup (one time)

1. Download `mcp-grafana_<OS>_<arch>.zip` from the official releases at <https://github.com/grafana/mcp-grafana/releases>. We tested v2.10.0 with Grafana 11.4.0. Check the SHA-256 against `checksums.txt`.
2. Put `mcp-grafana(.exe)` somewhere stable, for example `C:\Users\<you>\bin\`.
3. Register it with your MCP client. For Claude Desktop, see [`claude_desktop_config.example.json`](claude_desktop_config.example.json). For Claude Code:
   ```
   claude mcp add grafana -e GRAFANA_URL=http://localhost:3000 -- C:\Users\<you>\bin\mcp-grafana.exe -t stdio
   ```
4. **No API key is needed.** The stack's Grafana runs with anonymous Admin access and has no data volume, so a service-account token would be lost every time the container is recreated. A stale `GRAFANA_API_KEY` or `GRAFANA_SERVICE_ACCOUNT_TOKEN` makes every call fail with 401, so leave it out.
5. Restart the client and check that the tools load. For example, `search_dashboards` with query `Mumbai` should return both Mumbai Local dashboards.

Datasource UIDs: `prometheus`, `loki`, `tempo`.

## 2. Triage flow (about 5 minutes)

| # | Question | Tool | Query |
|---|---|---|---|
| 1 | What is firing? | `alerting_rules_read` | `{"operation":"list"}`: look at `state: firing` and the annotations, which include the dashboard panel and Tempo/Loki links |
| 2 | Which hop is erroring? | `query_prometheus` | `sum by (service, http_status_code) (increase(http_server_duration_milliseconds_count{service!="",http_target!="/health",http_status_code=~"5.."}[5m]))` |
| 3 | Which hop is slow? | `query_prometheus` | `histogram_quantile(0.95, sum by (le, service, http_target) (rate(http_server_duration_milliseconds_bucket{service!="",http_target!="/health"}[5m])))` |
| 4 | What does payment see from the gateway? | `query_prometheus` | `sum by (outcome) (increase(gateway_calls_total[5m]))` |
| 5 | What reached users? | `query_prometheus` | `sum by (outcome, error_code) (increase(payment_outcomes_total[5m]))` |
| 6 | Did money go into limbo? | `query_prometheus` | `sum by (route_corridor) (increase(refund_required_inr_total[10m]))` |
| 7 | Find a failing request | `query_loki_logs` | `{service_name="payment-service"} \| severity_text=~"WARN.*\|ERROR"`: take its `trace_id` |
|   | or a failing span | `search_tempo_traces` | `{ resource.service.name = "mock-gateway" && span.http.status_code >= 500 }` or `{ name =~ "POST /charge" && duration > 2s }` |
| 8 | Get the booking and the hop | `query_loki_logs` | `{service_namespace="mumbai-local"} \| trace_id="<id>"`: one line per hop with `bookingId`, `gatewayMode` and `amountInr` |
|   |  | `get_tempo_trace` | `{"traceId":"<id>"}`: each span's duration and status, plus `booking.id` and `payment.amount_inr` |
| 9 | ₹ impact | `query_prometheus` | failed payments × fare: `sum by (route_corridor) (increase(payment_outcomes_total{outcome="failed"}[10m])) * 35`, plus refunds owed from row 6, plus `sum(held_unpaid_inr)` at risk |

Reading the signals:

| Gateway symptom | Likely mode |
|---|---|
| `/charge` 503 on every call, about 0 ms | `down` |
| Every charge about 10 s, timeouts | `slow` |
| Every charge about 3.5 s; REFUND_REQUIRED for payments that land after the 30 s hold | `limbo` |
| Some 503s plus spiky tail latency | `flaky` |
| **Every charge 1.5–4.5 s plus about 15% 503** | **`mystery`** |

Confirm with Loki: the gateway logs `charge requested in mode <mode>`, with `gatewayMode` in the structured metadata.

## 3. Rehearsal result (19 Dec 2026, `mystery` mode, 3 bookings/s)

Found blind with MCP tools only, then checked against `services/mock-gateway/app/main.py`.

- **Root cause:** the payment gateway's `mystery` fault. Every charge waits a random 1.5–4.5 s and about 15% fail with 503 (`MYSTERY_GATEWAY_FAILURE`). We measured gateway `/charge` p95 at 4.8 s (normally about 5 ms) and 12.2% of payments failed. No other service had its own errors.
- **Failing hop:** `payment-service → mock-gateway POST /charge`. In trace `508d10ce6219a228d8d472c1ac07145d` the gateway span ran 2.85 s and then returned 503. payment-service logged `Payment gateway unavailable: HTTPStatusError` and returned 503, and booking-service returned 503 `PAYMENT_GATEWAY_UNAVAILABLE`.
- **Affected booking:** `17d94ce8-7c32-48bc-9891-911a203e3c85`, ₹35. It stays `HELD`; the commuter can retry or the hold expires.
- **₹ impact (5 min):** about ₹401 of failed fares (central ₹219, harbour ₹109, western ₹73). There were no REFUND_REQUIRED events, because a failed charge takes no money. Pay latency at booking-service rose to p95 4.9 s.
- **Alerts:** chaos started at 14:36:20.
  - *Payment gateway SLO fast burn* went Pending at 14:37 and fired at 14:38. 12% failures is about 12× burn. It cleared at 14:39 after the reset.
  - *Gateway p95 above 2 s* went Pending at 14:37 and fired at 14:39.
  - Each annotation links to the dashboard panel, the Tempo search and the Loki query.

Afterwards, put the gateway back: `POST http://localhost:8005/admin/mode {"mode":"ok"}`.

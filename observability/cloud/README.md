# Grafana Cloud export (opt-in)

The Collector can send the same traces, metrics and logs to Grafana Cloud as well as to the local
Tempo, Prometheus and Loki. It is off by default: `docker compose up -d` stays local-only.

## Turn it on

1. In the Grafana Cloud portal, open your stack, then **OpenTelemetry → Configure**.
   Note the **OTLP endpoint** and **Instance ID**, and click **Generate now** to create a token.
   The token needs `metrics:write`, `logs:write` and `traces:write`. The read-only tokens that
   the hosted Grafana data sources use are refused with `invalid scope requested`.
2. Copy `grafana-cloud.env.example` to `grafana-cloud.env` in this folder (git-ignored) and fill in
   the three values. Do not paste the token anywhere else.
3. Restart only the Collector with the cloud overlay:

   ```
   docker compose -f docker-compose.yml -f docker-compose.cloud.yml up -d otel-collector
   ```

Back to local-only: `docker compose up -d otel-collector`.

## Check it is working

- Collector logs: `docker logs otel-collector 2>&1 | grep grafanacloud` should be empty.
  `401 ... invalid scope requested` means a read-only token; `invalid token` means a wrong token or instance ID.
- Local Prometheus, per exporter:
  `sum by (exporter) (rate(otelcol_exporter_sent_spans[5m]))` and the matching
  `otelcol_exporter_send_failed_spans`, `..._metric_points`, `..._log_records`.
- Grafana Cloud → Explore: `{service_name="booking-service"}` in Loki, `{resource.service.name="booking-service"}`
  in Tempo, `booking_transitions_total` in Prometheus.

## Why the local stack cannot break

- Cloud is one more exporter after the same processors (health filter, PII redaction, tail sampling,
  cardinality transforms). Grafana Cloud receives exactly what local receives, already redacted.
- Every pipeline ends in `batch`, which exports in the background. A cloud error is logged by the Collector;
  it is never returned to the services and never stops the local exporters.
- The cloud queue (200 batches) and retries (2 minutes) are bounded, so an outage cannot grow Collector memory.
- Nothing in the services, the API contracts or the base Collector config changes.

Tested on 19 Dec 2026 with 90 s of steady traffic per case:

| Cloud state | Local Tempo / Prometheus / Loki exporters | Cloud exporter | Collector memory |
|---|---|---|---|
| Rejecting (401) | 4,910 spans, 2,438 points, 1,641 logs sent, 0 failed | all rejected and dropped | 97 MiB of 192 |
| Unreachable (timeouts) | 5,097 spans, 1,334 points, 1,696 logs sent, 0 failed | queue peaked at 66 of 200 | 97 MiB of 192 |

## Not included

- The Collector's own metrics and anything Prometheus scrapes locally stay local.
- Dashboards, alert rules and the two Scenes apps are not uploaded. Grafana Cloud does not load unsigned
  plugins, and the dashboards refer to the local data source UIDs (`prometheus`, `loki`, `tempo`).

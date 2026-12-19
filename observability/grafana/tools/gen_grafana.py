"""Generates provisioned Grafana dashboards + alert rules for Track 3 (run from the repo root)."""
import json
import os
import urllib.parse

import yaml

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
TEMPO = {"type": "tempo", "uid": "tempo"}
GRAFANA = "http://localhost:3000"
C = 'route_corridor=~"$corridor"'
GW = 'service="mock-gateway",http_target="/charge"'


def explore(ds, query):
    q = {"refId": "A", "datasource": ds}
    q.update(query)
    panes = {"a": {"datasource": ds["uid"], "queries": [q], "range": {"from": "now-30m", "to": "now"}}}
    return GRAFANA + "/explore?schemaVersion=1&orgId=1&panes=" + urllib.parse.quote(json.dumps(panes, separators=(",", ":")))


TEMPO_REFUNDS = explore(TEMPO, {"queryType": "traceql", "query": "{ span.refund.required = true }", "limit": 50})
LOKI_REFUNDS = explore(LOKI, {"expr": '{service_name="booking-service"} |= "REFUND_REQUIRED"'})
TEMPO_GATEWAY_ERRORS = explore(TEMPO, {"queryType": "traceql", "query": '{ resource.service.name = "payment-service" && status = error } || { resource.service.name = "mock-gateway" && span.http.status_code >= 500 }', "limit": 50})
LOKI_GATEWAY = explore(LOKI, {"expr": '{service_name=~"payment-service|mock-gateway"} |~ "(?i)gateway|charge"'})
TEMPO_SLOW_CHARGE = explore(TEMPO, {"queryType": "traceql", "query": '{ resource.service.name = "mock-gateway" && name =~ "POST /charge" && duration > 2s }', "limit": 50})
TEMPO_EXPIRY = explore(TEMPO, {"queryType": "traceql", "query": '{ name = "expiry_job.release_expired_holds" }', "limit": 50})
LOKI_EXPIRY = explore(LOKI, {"expr": '{service_name="seat-service"} |= "expiry job released"'})
TEMPO_NOTIFY = explore(TEMPO, {"queryType": "traceql", "query": '{ resource.service.name = "notification-service" && span.http.status_code >= 500 }', "limit": 50})
LOKI_NOTIFY = explore(LOKI, {"expr": '{service_name="booking-service"} |= "notification"'})

# ------------------------------------------------------------------ panel helpers
_id = [0]


def nid():
    _id[0] += 1
    return _id[0]


def prom(expr, legend="", exemplar=False, instant=False, ref="A"):
    t = {"refId": ref, "datasource": PROM, "expr": expr, "legendFormat": legend or "__auto", "exemplar": exemplar}
    t.update({"instant": True, "range": False} if instant else {"range": True})
    return t


def row(title, y):
    return {"id": nid(), "type": "row", "title": title, "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []}


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def stat(title, targets, x, y, w=6, h=5, unit="none", desc="", th=None, decimals=None, links=None,
         color_mode="background"):
    fc = {"unit": unit, "thresholds": th or thresholds((None, "green")), "color": {"mode": "thresholds"},
          # 0/0 on a quiet line is "no traffic", not an outage
          "mappings": [{"type": "special", "options": {"match": "nan", "result": {"text": "no traffic", "color": "text"}}},
                       {"type": "special", "options": {"match": "null", "result": {"text": "no traffic", "color": "text"}}}]}
    if decimals is not None:
        fc["decimals"] = decimals
    if links:
        fc["links"] = links
    return {"id": nid(), "type": "stat", "title": title, "description": desc, "datasource": PROM, "targets": targets,
            "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "fieldConfig": {"defaults": fc, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": color_mode, "graphMode": "area", "textMode": "auto", "justifyMode": "auto"}}


def ts(title, targets, x, y, w=12, h=8, unit="none", desc="", stack=False, links=None, th=None):
    custom = {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 18 if stack else 8, "showPoints": "never",
              "stacking": {"mode": "normal" if stack else "none", "group": "A"}, "spanNulls": True}
    if th:
        custom["thresholdsStyle"] = {"mode": "line+area"}
    d = {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"}, "min": 0}
    if th:
        d["thresholds"] = th
    if links:
        d["links"] = links
    return {"id": nid(), "type": "timeseries", "title": title, "description": desc, "datasource": PROM,
            "targets": targets, "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"legend": {"displayMode": "table", "placement": "right", "calcs": ["lastNotNull", "max"]},
                        "tooltip": {"mode": "multi", "sort": "desc"}}}


def bargauge(title, targets, x, y, w=8, h=8, unit="none", desc=""):
    return {"id": nid(), "type": "bargauge", "title": title, "description": desc, "datasource": PROM,
            "targets": targets, "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "fieldConfig": {"defaults": {"unit": unit, "color": {"mode": "continuous-BlYlRd"}, "min": 0}, "overrides": []},
            "options": {"orientation": "horizontal", "displayMode": "gradient", "showUnfilled": True,
                        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}}


def logs(title, expr, x, y, w=12, h=9, desc=""):
    return {"id": nid(), "type": "logs", "title": title, "description": desc, "datasource": LOKI,
            "targets": [{"refId": "A", "datasource": LOKI, "expr": expr, "queryType": "range"}],
            "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True,
                        "sortOrder": "Descending", "prettifyLogMessage": False, "dedupStrategy": "none"}}


def traces_table(title, traceql, x, y, w=12, h=9, desc=""):
    return {"id": nid(), "type": "table", "title": title, "description": desc, "datasource": TEMPO,
            "targets": [{"refId": "A", "datasource": TEMPO, "queryType": "traceql", "query": traceql,
                         "limit": 20, "tableType": "traces"}],
            "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "fieldConfig": {"defaults": {}, "overrides": []}, "options": {"showHeader": True}}


def link(title, url):
    return {"title": title, "url": url, "targetBlank": True}


def dashboard(uid, title, desc, panels, variables):
    return {"uid": uid, "title": title, "description": desc, "tags": ["mumbai-local", "track3"],
            "timezone": "browser", "schemaVersion": 39, "version": 1, "editable": True, "graphTooltip": 1,
            "time": {"from": "now-30m", "to": "now"}, "refresh": "10s",
            "templating": {"list": variables}, "annotations": {"list": []},
            "links": [{"title": "Mumbai Local dashboards", "type": "dashboards", "tags": ["mumbai-local"],
                       "asDropdown": False, "includeVars": False, "keepTime": True}],
            "panels": panels}


corridor_var = {"name": "corridor", "label": "Corridor", "type": "query", "datasource": PROM,
                "definition": "label_values(booking_transitions_total, route_corridor)",
                "query": {"query": "label_values(booking_transitions_total, route_corridor)", "refId": "corridor"},
                "includeAll": True, "multi": True, "allValue": ".*", "refresh": 2, "sort": 1,
                "current": {"selected": True, "text": ["All"], "value": ["$__all"]}}

# ======================================================== dashboard 1: bookings, money, limbo
_id[0] = 0
P = []
y = 0
P.append(row("₹ at risk — paid without ticket (REFUND_REQUIRED) and unpaid holds", y))
y += 1
refund_links = [link("REFUND_REQUIRED traces in Tempo", TEMPO_REFUNDS), link("REFUND_REQUIRED logs in Loki", LOKI_REFUNDS)]
refund_stat = stat("₹ in limbo (paid, not ticketed)",
                   [prom(f'sum(increase(refund_required_inr_total{{{C}}}[$__range])) or vector(0)', "₹ in limbo", instant=True)],
                   0, y, unit="currencyINR", decimals=0, th=thresholds((None, "green"), (1, "red")), links=refund_links,
                   desc="Rupees charged for bookings whose seats were released before confirmation. Each one needs a refund.")
P.append(refund_stat)
P.append(stat("Refunds required",
              [prom(f'sum(increase(refund_required_total{{{C}}}[$__range])) or vector(0)', "refunds", instant=True)],
              6, y, decimals=0, th=thresholds((None, "green"), (1, "red")), links=refund_links,
              desc="REFUND_REQUIRED events: paid, but the hold expired mid-payment."))
P.append(stat("₹ held, not yet paid (now)", [prom(f'sum(held_unpaid_inr{{{C}}}) or vector(0)', "₹ held", instant=True)],
              12, y, unit="currencyINR", decimals=0, th=thresholds((None, "blue")), color_mode="value",
              desc="Revenue in live HELD bookings. If the gateway slows, this is the money at risk of limbo or expiry."))
P.append(stat("Payment success rate",
              [prom(f'sum(increase(payment_outcomes_total{{outcome="charged",{C}}}[$__range])) / '
                    f'sum(increase(payment_outcomes_total{{{C}}}[$__range]))', "success", instant=True)],
              18, y, unit="percentunit", decimals=1, th=thresholds((None, "red"), (0.95, "orange"), (0.99, "green")),
              desc="Charged / (charged + failed) as seen by booking-service."))
y += 5
P.append(ts("₹ entering limbo, per corridor (per minute)",
            [prom(f'sum by (route_corridor) (increase(refund_required_inr_total{{{C}}}[1m]))', "{{route_corridor}}", exemplar=True)],
            0, y, unit="currencyINR", stack=True, links=refund_links,
            desc="Exemplar dots link straight to the REFUND_REQUIRED trace."))
P.append(ts("₹ held and unpaid, per corridor", [prom(f'sum by (route_corridor) (held_unpaid_inr{{{C}}})', "{{route_corridor}}")],
            12, y, unit="currencyINR", stack=True))
y += 8
P.append(traces_table("REFUND_REQUIRED traces (click a trace ID)", "{ span.refund.required = true }", 0, y,
                      desc="Payments that went through after the seats were released. Kept at 100% by tail sampling."))
P.append(logs("REFUND_REQUIRED log lines (bookingId, trace link)", '{service_name="booking-service"} |= "REFUND_REQUIRED"', 12, y,
              desc="Expand a line and use 'Open trace in Tempo'."))
y += 9
P.append(row("Booking funnel per corridor", y))
y += 1
P.append(ts("Booking transitions per second",
            [prom(f'sum by (status) (rate(booking_transitions_total{{{C}}}[1m]))', "{{status}}", exemplar=True)],
            0, y, w=10, unit="ops", desc="HELD → CONFIRMED / CANCELLED / EXPIRED."))
P.append(bargauge("Funnel in time range (corridor × status)",
                  [prom(f'sum by (route_corridor, status) (increase(booking_transitions_total{{{C}}}[$__range]))',
                        "{{route_corridor}} {{status}}", instant=True)], 10, y, w=8))
P.append(stat("Completion rate (CONFIRMED / HELD)",
              [prom(f'sum(increase(booking_transitions_total{{status="CONFIRMED",{C}}}[$__range])) / '
                    f'sum(increase(booking_transitions_total{{status="HELD",{C}}}[$__range]))', "completion", instant=True)],
              18, y, w=6, h=4, unit="percentunit", decimals=1, th=thresholds((None, "red"), (0.5, "orange"), (0.7, "green"))))
P.append(stat("Seat holds expired", [prom('sum(increase(holds_expired_total[$__range])) or vector(0)', "expired", instant=True)],
              18, y + 4, w=6, h=4, decimals=0, th=thresholds((None, "green"), (20, "orange"), (100, "red")),
              links=[link("Expiry-job traces (span links to each booking)", TEMPO_EXPIRY), link("Expiry-job logs", LOKI_EXPIRY)]))
y += 8
expiry_panel = ts("Seat holds expired vs holds created (per minute)", [
    prom('sum(increase(holds_expired_total[1m]))', "seats released by expiry job", ref="A"),
    prom(f'sum(increase(booking_transitions_total{{status="HELD",{C}}}[1m]))', "holds created", ref="B")],
    0, y, links=[link("Expiry-job traces", TEMPO_EXPIRY)])
P.append(expiry_panel)
P.append(ts("Bookings HELD per corridor (per minute)",
            [prom(f'sum by (route_corridor) (increase(booking_transitions_total{{status="HELD",{C}}}[1m]))', "{{route_corridor}}")],
            12, y, stack=True))
y += 8
P.append(row("Double taps and conflicts (409 / 422 / idempotent replays)", y))
y += 1
P.append(ts("Business errors by code (409 / 422)",
            [prom('sum by (status, error_code) (rate(app_errors_total{status=~"409|422"}[1m]))', "{{status}} {{error_code}}", exemplar=True)],
            0, y, unit="reqps", stack=True,
            desc="SEAT_UNAVAILABLE = seat race; PAYMENT_IN_PROGRESS / IDEMPOTENCY_KEY_REUSED = double taps; HOLD_EXPIRED = paid too late."))
P.append(ts("Idempotent replays vs conflicts", [
    prom('sum(rate(idempotent_replays_total[1m]))', "safe replays (same key, same body)", ref="A"),
    prom('sum(rate(app_errors_total{status="409",error_code=~"PAYMENT_IN_PROGRESS|REQUEST_IN_PROGRESS|PAYMENT_ALREADY_EXISTS"}[1m]))',
         "409 in progress / already paid", ref="B"),
    prom('sum(rate(app_errors_total{status="422"}[1m]))', "422 key reused with a different body", ref="C")],
    12, y, unit="reqps"))
business = dashboard("mumbai-local-business", "Mumbai Local — Bookings, Money & Limbo",
                     "Corridor funnel, ₹ at risk and paid-without-ticket (REFUND_REQUIRED) limbo.", P, [corridor_var])
REFUND_PANEL = refund_stat["id"]
EXPIRY_PANEL = expiry_panel["id"]

# ======================================================== dashboard 2: services, gateway, pipeline
_id[0] = 0
S = []
y = 0
S.append(row("Payment gateway", y))
y += 1
gw_links = [link("Failed gateway calls in Tempo", TEMPO_GATEWAY_ERRORS), link("Gateway logs in Loki", LOKI_GATEWAY)]
S.append(stat("Gateway success (5m)",
              [prom('sum(rate(gateway_calls_total{outcome="ok"}[5m])) / sum(rate(gateway_calls_total[5m]))', "ok", instant=True)],
              0, y, unit="percentunit", decimals=2, th=thresholds((None, "red"), (0.95, "orange"), (0.99, "green")), links=gw_links,
              desc="From payment-service's side, so timeouts count as failures. SLO: 99%."))
S.append(stat("Error-budget burn (5m)",
              [prom('(sum(rate(gateway_calls_total{outcome!="ok"}[5m])) / sum(rate(gateway_calls_total[5m]))) / 0.01', "burn", instant=True)],
              6, y, decimals=1, th=thresholds((None, "green"), (1, "orange"), (6, "red")), links=gw_links,
              desc="1 = spending the budget exactly as fast as a 99% SLO allows. Pages above 6x on both 5m and 1m windows."))
S.append(stat("Gateway p95 latency (5m)",
              [prom(f'histogram_quantile(0.95, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{GW}}}[5m])))', "p95", instant=True)],
              12, y, unit="ms", decimals=0, th=thresholds((None, "green"), (1000, "orange"), (2000, "red")),
              links=[link("Slow /charge traces", TEMPO_SLOW_CHARGE)]))
S.append(stat("Gateway 5xx (last 5m)",
              [prom(f'sum(increase(http_server_duration_milliseconds_count{{{GW},http_status_code=~"5.."}}[5m])) or vector(0)', "5xx", instant=True)],
              18, y, decimals=0, th=thresholds((None, "green"), (1, "red")), links=gw_links))
y += 5
S.append(ts("Gateway calls by outcome (payment-service view)", [prom('sum by (outcome) (rate(gateway_calls_total[1m]))', "{{outcome}}")],
            0, y, unit="reqps", stack=True, links=gw_links))
lat_panel = ts("Gateway /charge latency (click an exemplar dot → trace)", [
    prom(f'histogram_quantile(0.50, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{GW}}}[1m])))', "p50", exemplar=True, ref="A"),
    prom(f'histogram_quantile(0.95, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{GW}}}[1m])))', "p95", exemplar=True, ref="B"),
    prom(f'histogram_quantile(0.99, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{GW}}}[1m])))', "p99", exemplar=True, ref="C")],
    12, y, unit="ms", th=thresholds((None, "green"), (2000, "red")))
S.append(lat_panel)
y += 8
burn_panel = ts("Error-budget burn rate, 5m and 1m windows", [
    prom('(sum(rate(gateway_calls_total{outcome!="ok"}[5m])) / sum(rate(gateway_calls_total[5m]))) / 0.01', "burn 5m", ref="A"),
    prom('(sum(rate(gateway_calls_total{outcome!="ok"}[1m])) / sum(rate(gateway_calls_total[1m]))) / 0.01', "burn 1m", ref="B")],
    0, y, th=thresholds((None, "green"), (6, "red")),
    desc="Pages when both lines are above 6 and there were at least 20 gateway calls in 5m.")
S.append(burn_panel)
PAY = 'service="booking-service",http_target="/api/v1/bookings/{booking_id}/pay"'
S.append(ts("End-to-end pay latency at booking-service", [
    prom(f'histogram_quantile(0.95, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{PAY}}}[1m])))', "p95", exemplar=True, ref="A"),
    prom(f'histogram_quantile(0.99, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{PAY}}}[1m])))', "p99", exemplar=True, ref="B")],
    12, y, unit="ms"))
y += 8
S.append(row("RED per service", y))
y += 1
S.append(ts("Requests per second by service",
            [prom('sum by (service) (rate(http_server_duration_milliseconds_count{service!="",http_target!="/health"}[1m]))', "{{service}}")],
            0, y, w=8, unit="reqps"))
S.append(ts("5xx error ratio by service",
            [prom('sum by (service) (rate(http_server_duration_milliseconds_count{service!="",http_status_code=~"5.."}[1m])) / '
                  'sum by (service) (rate(http_server_duration_milliseconds_count{service!=""}[1m]))', "{{service}}")],
            8, y, w=8, unit="percentunit", th=thresholds((None, "green"), (0.05, "red"))))
S.append(ts("p95 latency by service and route",
            [prom('histogram_quantile(0.95, sum by (le, service, http_target) '
                  '(rate(http_server_duration_milliseconds_bucket{service!="",http_target!="/health"}[1m])))',
                  "{{service}} {{http_target}}", exemplar=True)],
            16, y, w=8, unit="ms"))
y += 8
notify_links = [link("Failed notifications in Tempo", TEMPO_NOTIFY), link("Booking-side notification logs", LOKI_NOTIFY)]
NOTIF = 'service="notification-service",http_method="POST"'
notify_panel = ts("Notification drops — booking still returns 200 (silent failure)", [
    prom(f'sum(rate(http_server_duration_milliseconds_count{{{NOTIF},http_status_code=~"5.."}}[1m])) / '
         f'sum(rate(http_server_duration_milliseconds_count{{{NOTIF}}}[1m]))', "notifications failed", ref="A")],
    0, y, unit="percentunit", th=thresholds((None, "green"), (0.20, "red")), links=notify_links,
    desc="Best-effort notifications: when they fail, the booking still says CONFIRMED but the commuter never gets the ticket message.")
S.append(notify_panel)
S.append(ts("4xx by service (business rejections)",
            [prom('sum by (service, http_status_code) (rate(http_server_duration_milliseconds_count{service!="",http_status_code=~"4.."}[1m]))',
                  "{{service}} {{http_status_code}}")],
            12, y, unit="reqps", stack=True))
y += 8
S.append(logs("Warnings and errors, all services", '{service_name=~".+"} | severity_text=~"WARN.*|ERROR"', 0, y, w=24, h=9,
              desc="Each line carries trace_id, bookingId and correlationId."))
y += 9
S.append(row("Telemetry pipeline — what the Collector keeps vs drops", y))
y += 1
J = 'job="otel-collector-internal"'
S.append(stat("Spans saved (5m)",
              [prom(f'1 - sum(rate(otelcol_exporter_sent_spans{{{J},exporter="otlp/tempo"}}[5m])) / '
                    f'sum(rate(otelcol_receiver_accepted_spans{{{J}}}[5m]))', "saved", instant=True)],
              0, y, w=6, unit="percentunit", decimals=0, th=thresholds((None, "blue")), color_mode="value",
              desc="/health spans dropped + routine traces sampled at 20%. Errors, slow, 4xx/5xx and REFUND_REQUIRED are always kept."))
S.append(stat("Metric points saved (5m)",
              [prom(f'1 - sum(rate(otelcol_exporter_sent_metric_points{{{J},exporter="prometheus"}}[5m])) / '
                    f'sum(rate(otelcol_receiver_accepted_metric_points{{{J}}}[5m]))', "saved", instant=True)],
              6, y, w=6, unit="percentunit", decimals=0, th=thresholds((None, "blue")), color_mode="value"))
S.append(stat("Live Prometheus series", [prom('prometheus_tsdb_head_series', "series", instant=True)],
              12, y, w=6, decimals=0, th=thresholds((None, "blue")), color_mode="value"))
S.append(stat("Traces kept by tail sampling (5m)",
              [prom(f'sum(rate(otelcol_processor_tail_sampling_global_count_traces_sampled{{{J},sampled="true"}}[5m])) / '
                    f'sum(rate(otelcol_processor_tail_sampling_global_count_traces_sampled{{{J}}}[5m]))', "kept", instant=True)],
              18, y, w=6, unit="percentunit", decimals=0, th=thresholds((None, "blue")), color_mode="value"))
y += 5
S.append(ts("Spans: received vs stored in Tempo", [
    prom(f'sum(rate(otelcol_receiver_accepted_spans{{{J}}}[1m]))', "received", ref="A"),
    prom(f'sum(rate(otelcol_exporter_sent_spans{{{J},exporter="otlp/tempo"}}[1m]))', "stored", ref="B")], 0, y, unit="ops"))
S.append(ts("Tail-sampling decisions by policy",
            [prom(f'sum by (policy) (rate(otelcol_processor_tail_sampling_count_traces_sampled{{{J},sampled="true"}}[1m]))', "{{policy}}")],
            12, y, unit="ops", stack=True))
services = dashboard("mumbai-local-services", "Mumbai Local — Services, Gateway & Pipeline",
                     "RED per service, payment-gateway SLO burn, silent notification drops, and Collector savings.", S, [])
BURN_PANEL = burn_panel["id"]
LAT_PANEL = lat_panel["id"]
NOTIFY_PANEL = notify_panel["id"]


# ======================================================== alert rules
def rule(uid, title, expr, summary, description, severity, dash, panel, for_="0s", extra=None):
    def q(ref, e):
        return {"refId": ref, "relativeTimeRange": {"from": 600, "to": 0}, "datasourceUid": "prometheus",
                "model": {"refId": ref, "expr": e, "instant": True, "intervalMs": 1000, "maxDataPoints": 43200}}
    data = [q("A", expr)] + [q(r, e) for r, e in (extra or {}).items()]
    data.append({"refId": "C", "datasourceUid": "__expr__",
                 "model": {"refId": "C", "type": "threshold", "expression": "A",
                           "conditions": [{"evaluator": {"type": "gt", "params": [0]}}]}})
    return {"uid": uid, "title": title, "condition": "C", "data": data, "noDataState": "OK", "execErrState": "Error",
            "for": for_, "isPaused": False, "labels": {"severity": severity, "team": "mumbai-local-sre"},
            "annotations": {"summary": summary, "description": description, "__dashboardUid__": dash,
                            "__panelId__": str(panel), "runbook_url": GRAFANA + f"/d/{dash}"}}


def val(ref="A", fmt=None):
    """Template for a query value that says n/a instead of failing when the query returned nothing."""
    pipe = "humanizePercentage" if fmt is None else 'printf "' + fmt + '"'
    return "{{ if $values." + ref + ".Value }}{{ $values." + ref + ".Value | " + pipe + " }}{{ else }}n/a{{ end }}"


V = val("A", "%.0f")
rules_money = [rule(
    "paid-without-ticket", "Paid without ticket (REFUND_REQUIRED)",
    'sum by (route_corridor) (increase(refund_required_total[5m])) > 0',
    "₹ in limbo on the {{ $labels.route_corridor }} line: commuters charged but seats released",
    V + ' REFUND_REQUIRED event(s) in 5m on {{ $labels.route_corridor }}, about ₹' + val("B", "%.0f") + '. '
    "Every one is a commuter who paid and has no ticket. No noise guard on purpose: a single event is real money.\n"
    f"Traces: {TEMPO_REFUNDS}\nLogs: {LOKI_REFUNDS}",
    "critical", "mumbai-local-business", REFUND_PANEL,
    extra={"B": 'sum by (route_corridor) (increase(refund_required_inr_total[5m]))'})]
BURN = '((sum(rate(gateway_calls_total{outcome!="ok"}[%s])) / sum(rate(gateway_calls_total[%s]))) / 0.01)'
rules_gateway = [
    rule("gateway-slo-fast-burn", "Payment gateway SLO fast burn (errors + timeouts)",
         (BURN % ("5m", "5m")) + " > 6 and on() " + (BURN % ("1m", "1m")) + " > 6"
         " and on() sum(increase(gateway_calls_total[5m])) >= 20",
         'Payment gateway is burning its 99% error budget ' + val("A", "%.1f") + 'x too fast',
         'Over 6% of gateway calls failed or timed out on both the 5m and 1m windows (burn ' + val("A", "%.1f") + 'x). '
         "Guarded: needs at least 20 calls in 5m, so a quiet line cannot page.\n"
         f"Failed calls: {TEMPO_GATEWAY_ERRORS}\nLogs: {LOKI_GATEWAY}",
         "critical", "mumbai-local-services", BURN_PANEL, for_="1m"),
    rule("gateway-latency-slo", "Payment gateway p95 latency above 2s",
         f'histogram_quantile(0.95, sum by (le) (rate(http_server_duration_milliseconds_bucket{{{GW}}}[5m]))) > 2000'
         f' and on() sum(increase(http_server_duration_milliseconds_count{{{GW}}}[5m])) >= 20',
         "Gateway p95 is " + V + " ms: holds will expire mid-payment",
         "Slow approvals turn into REFUND_REQUIRED (paid after the 30s hold) and expired holds. "
         "Guarded: at least 20 charges in 5m.\n"
         f"Slow charges: {TEMPO_SLOW_CHARGE}",
         "warning", "mumbai-local-services", LAT_PANEL, for_="2m"),
]
rules_flow = [
    rule("hold-expiry-spike", "High seat-hold expiry",
         '(sum(increase(holds_expired_total[10m])) / clamp_min(sum(increase(booking_transitions_total{status="HELD"}[10m])), 1)) > 0.25'
         ' and on() sum(increase(booking_transitions_total{status="HELD"}[10m])) >= 10',
         val() + " of seat holds expired unpaid in the last 10m",
         "Commuters are holding seats but not completing payment (slow gateway, failed payments or abandoned taps). "
         "Guarded: at least 10 holds created in 10m.\n"
         f"Expiry-job traces (span-linked to each booking): {TEMPO_EXPIRY}\nLogs: {LOKI_EXPIRY}",
         "warning", "mumbai-local-business", EXPIRY_PANEL, for_="2m"),
    rule("notification-drops", "Notification drops (booking confirmed, commuter not told)",
         f'sum(rate(http_server_duration_milliseconds_count{{{NOTIF},http_status_code=~"5.."}}[10m]))'
         f' / sum(rate(http_server_duration_milliseconds_count{{{NOTIF}}}[10m])) > 0.20'
         f' and on() sum(increase(http_server_duration_milliseconds_count{{{NOTIF}}}[10m])) >= 20',
         val() + " of ticket notifications failed in 10m",
         "Silent failure: the booking API still returns 200 CONFIRMED, but the commuter never receives the ticket message. "
         "Threshold 20% sits above the starter's built-in NOTIFICATION_FAILURE_RATE=0.10, so normal load stays quiet. "
         "Guarded: at least 20 notifications in 10m.\n"
         f"Failed notifications: {TEMPO_NOTIFY}\nLogs: {LOKI_NOTIFY}",
         "warning", "mumbai-local-services", NOTIFY_PANEL, for_="5m"),
]
alerting = {"apiVersion": 1, "groups": [
    {"orgId": 1, "name": "money-in-limbo", "folder": "Mumbai Local SRE", "interval": "30s", "rules": rules_money},
    {"orgId": 1, "name": "payment-gateway", "folder": "Mumbai Local SRE", "interval": "30s", "rules": rules_gateway},
    {"orgId": 1, "name": "booking-flow", "folder": "Mumbai Local SRE", "interval": "1m", "rules": rules_flow},
]}

# ------------------------------------------------------------------ write files
os.makedirs("observability/grafana/dashboards", exist_ok=True)
os.makedirs("observability/grafana/provisioning/dashboards", exist_ok=True)
os.makedirs("observability/grafana/provisioning/alerting", exist_ok=True)
for d in (business, services):
    with open(f"observability/grafana/dashboards/{d['uid']}.json", "w", encoding="utf8", newline="\n") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
        f.write("\n")
with open("observability/grafana/provisioning/dashboards/dashboards.yml", "w", encoding="utf8", newline="\n") as f:
    f.write("apiVersion: 1\n\nproviders:\n  - name: mumbai-local\n    folder: Mumbai Local SRE\n    type: file\n"
            "    disableDeletion: true\n    allowUiUpdates: false\n    updateIntervalSeconds: 30\n"
            "    options:\n      path: /var/lib/grafana/dashboards\n")
with open("observability/grafana/provisioning/alerting/mumbai-local-alerts.yml", "w", encoding="utf8", newline="\n") as f:
    f.write("# Grafana Unified Alerting rules for Mumbai Local, provisioned from file.\n"
            "# Templates use Go templating ({{ $labels.x }}, {{ $values.A.Value }}).\n")
    yaml.safe_dump(alerting, f, sort_keys=False, allow_unicode=True, width=1000)
print("business panels:", len(business["panels"]), "| services panels:", len(services["panels"]),
      "| alert rules:", sum(len(g["rules"]) for g in alerting["groups"]),
      "| panel ids used by alerts:", REFUND_PANEL, EXPIRY_PANEL, BURN_PANEL, LAT_PANEL, NOTIFY_PANEL)

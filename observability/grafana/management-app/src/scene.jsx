import React from 'react';
import { EmbeddedScene, SceneCSSGridLayout, SceneDataTransformer, SceneFlexItem, SceneFlexLayout, SceneQueryRunner, SceneReactObject,
  SceneRefreshPicker, SceneTimePicker, SceneTimeRange, SceneVariableSet, TextBoxVariable, VizPanel } from '@grafana/scenes';
import { ASSUMPTIONS } from './assumptions';
import { AssumptionsEditor, LossModel } from './LossModel';

const PROM = { type: 'prometheus', uid: 'prometheus' };
const R = '$__range';
const I = '$__interval';
const inc = (metric, w) => `(sum(increase(${metric}[${w}])) or vector(0))`;
const NOTIF_FAIL = 'http_server_duration_milliseconds_count{service="notification-service",http_method="POST",http_status_code=~"5.."}';
const CONFIRMED = 'booking_transitions_total{status="CONFIRMED"}';

// rupee estimates in PromQL, using the same assumptions (scene variables) as the loss model
// seat holds released unpaid by the seat-service expiry job (1 seat per booking); booking-service only marks
// EXPIRED lazily when a booking is read, so its counter undercounts
const EXPIRED_HOLDS = 'holds_expired_total';
const lostSales = (w) => `clamp_min(${inc(EXPIRED_HOLDS, w)} - ($base_expiry / 100) * ${inc('booking_transitions_total{status="HELD"}', w)}, 0) * $fare`;
const refunds = (w) => inc('refund_required_inr_total', w);
const refundOps = (w) => `${inc('refund_required_total', w)} * $refund_cost`;
const support = (w) => `${inc(NOTIF_FAIL, w)} * ($contact_rate / 100) * $contact_cost`;
const totalLoss = (w) => `${lostSales(w)} + ${refunds(w)} + ${refundOps(w)} + ${support(w)}`;
const revenue = (w) => `${inc(CONFIRMED, w)} * $fare`;
const IMPAIRED_MIN = `sum_over_time(((sum(rate(gateway_calls_total{outcome!="ok"}[1m])) / sum(rate(gateway_calls_total[1m]))) > bool 0.05)[${R}:1m]) or vector(0)`;

const q = (refId, expr, extra = {}) => ({ refId, expr, datasource: PROM, ...extra });
const instant = (queries) => new SceneQueryRunner({ datasource: PROM, queries: queries.map((x) => ({ instant: true, range: false, ...x })) });
const range = (queries) => new SceneQueryRunner({ datasource: PROM, minInterval: '1m', maxDataPoints: 120,
  queries: queries.map((x) => ({ instant: false, range: true, ...x })) });

function stat(title, expr, { unit = 'short', decimals = 0, description, thresholds, color = 'value' } = {}) {
  return new VizPanel({
    title, description, pluginId: 'stat', $data: instant([q('A', expr)]),
    options: { reduceOptions: { calcs: ['lastNotNull'], values: false, fields: '' }, graphMode: 'none',
      colorMode: color, textMode: 'value', justifyMode: 'center' },
    fieldConfig: { defaults: { unit, decimals, noValue: 'no data', color: { mode: 'thresholds' },
      thresholds: thresholds || { mode: 'absolute', steps: [{ color: 'text', value: null }] } }, overrides: [] },
  });
}

function header() {
  return new SceneReactObject({ reactNode: (
    <div style={{ marginBottom: 4 }}>
      <h2 style={{ margin: 0 }}>Mumbai Local — business & losses</h2>
      <p style={{ margin: '4px 0 0', opacity: 0.75 }}>
        Ticket revenue, what incidents cost us, and whether to make or buy payment-gateway failover.
        Counts come from live telemetry; every ₹ figure is an <b>estimate</b> using the assumptions at the bottom of the page.
      </p>
    </div>) });
}

export function buildScene() {
  const variables = new SceneVariableSet({
    variables: ASSUMPTIONS.map((a) => new TextBoxVariable({ name: a.name, label: a.label, value: a.value })),
  });

  const kpis = new SceneCSSGridLayout({ templateColumns: 'repeat(6, minmax(0, 1fr))', autoRows: '120px', rowGap: 1, columnGap: 1, md: { templateColumns: 'repeat(3, minmax(0, 1fr))', autoRows: '120px' }, children: [
    stat('Tickets sold', inc(CONFIRMED, R), { description: 'Bookings that reached CONFIRMED in the selected range.' }),
    stat('Revenue booked', revenue(R), { unit: 'currencyINR', description: 'Confirmed bookings × fare (assumption).' }),
    stat('Payment success', `${inc('payment_outcomes_total{outcome="charged"}', R)} / clamp_min(${inc('payment_outcomes_total', R)}, 1)`,
      { unit: 'percentunit', decimals: 1, color: 'background', description: 'Charged ÷ all payment attempts, as seen by booking-service.',
        thresholds: { mode: 'absolute', steps: [{ color: 'red', value: null }, { color: 'orange', value: 0.95 }, { color: 'green', value: 0.99 }] } }),
    stat('Estimated loss', totalLoss(R), { unit: 'currencyINR', color: 'background', description: 'Lost sales + refunds + refund handling + support contacts. See the breakdown below.',
      thresholds: { mode: 'absolute', steps: [{ color: 'green', value: null }, { color: 'orange', value: 1 }, { color: 'red', value: 1000 }] } }),
    stat('Loss share of revenue', `(${totalLoss(R)}) / clamp_min((${revenue(R)}) + (${totalLoss(R)}), 1)`,
      { unit: 'percentunit', decimals: 1, description: 'Estimated loss ÷ (revenue booked + estimated loss).' }),
    stat('Gateway impaired', IMPAIRED_MIN, { unit: 'm', color: 'background', description: 'Minutes in the range where over 5% of gateway charges failed or timed out.',
      thresholds: { mode: 'absolute', steps: [{ color: 'green', value: null }, { color: 'red', value: 1 }] } }),
  ] });

  const lossTrend = new SceneFlexItem({ minHeight: 280, body: new VizPanel({
    title: 'Estimated loss over time (₹ per interval)', pluginId: 'timeseries',
    description: 'Each bar = estimated ₹ lost in that interval, by cause.',
    $data: range([q('A', lostSales(I), { legendFormat: 'Lost ticket sales' }), q('B', refunds(I), { legendFormat: 'Fares refunded' }),
      q('C', refundOps(I), { legendFormat: 'Refund handling' }), q('D', support(I), { legendFormat: 'Support contacts' })]),
    options: { legend: { displayMode: 'list', placement: 'bottom', showLegend: true }, tooltip: { mode: 'multi', sort: 'desc' } },
    fieldConfig: { defaults: { unit: 'currencyINR', decimals: 0, min: 0, custom: { drawStyle: 'bars', fillOpacity: 80, lineWidth: 1,
      stacking: { mode: 'normal', group: 'A' } } }, overrides: [] },
  }) });

  const revenueTrend = new SceneFlexItem({ minHeight: 280, body: new VizPanel({
    title: 'Revenue booked vs estimated loss (₹ per interval)', pluginId: 'timeseries',
    $data: range([q('A', revenue(I), { legendFormat: 'Revenue booked' }), q('B', totalLoss(I), { legendFormat: 'Estimated loss' })]),
    options: { legend: { displayMode: 'list', placement: 'bottom', showLegend: true }, tooltip: { mode: 'multi' } },
    fieldConfig: { defaults: { unit: 'currencyINR', decimals: 0, min: 0, custom: { drawStyle: 'line', lineWidth: 2, fillOpacity: 15 } },
      overrides: [{ matcher: { id: 'byName', options: 'Estimated loss' }, properties: [{ id: 'color', value: { mode: 'fixed', fixedColor: 'red' } }] },
        { matcher: { id: 'byName', options: 'Revenue booked' }, properties: [{ id: 'color', value: { mode: 'fixed', fixedColor: 'green' } }] }] },
  }) });

  const corridors = new SceneFlexItem({ minHeight: 200, body: new VizPanel({
    title: 'By line (corridor)', pluginId: 'table',
    description: 'Lost sales are not split by line: the seat expiry job releases holds in one batch without a line label.',
    $data: new SceneDataTransformer({
      $data: instant([
        q('T', `sum by (route_corridor) (increase(${CONFIRMED.replace('}', ',route_corridor!="all"}')}[${R}]))`, { format: 'table' }),
        q('V', `sum by (route_corridor) (increase(${CONFIRMED.replace('}', ',route_corridor!="all"}')}[${R}])) * $fare`, { format: 'table' }),
        q('F', `sum by (route_corridor) (increase(payment_outcomes_total{outcome="failed"}[${R}]))`, { format: 'table' }),
        q('X', `sum by (route_corridor) (increase(refund_required_inr_total[${R}]))`, { format: 'table' }),
      ]),
      transformations: [{ id: 'merge', options: {} }, { id: 'organize', options: {
        excludeByName: { Time: true },
        renameByName: { route_corridor: 'Line', 'Value #T': 'Tickets sold', 'Value #V': 'Revenue booked',
          'Value #F': 'Failed payment attempts', 'Value #X': 'Fares refunded (paid, no ticket)' } } }],
    }),
    options: { showHeader: true, cellHeight: 'sm' },
    fieldConfig: { defaults: { decimals: 0, custom: { align: 'auto' } }, overrides: [
      { matcher: { id: 'byRegexp', options: 'Revenue.*|Fares.*' }, properties: [{ id: 'unit', value: 'currencyINR' }] }] },
  }) });

  const lossModel = new LossModel({ $data: instant([
    q('EXP', inc(EXPIRED_HOLDS, R)), q('HELD', inc('booking_transitions_total{status="HELD"}', R)),
    q('RINR', inc('refund_required_inr_total', R)), q('RN', inc('refund_required_total', R)), q('NF', inc(NOTIF_FAIL, R)),
    q('IMP', IMPAIRED_MIN), q('CONF', inc(CONFIRMED, R)), q('FAIL', inc('payment_outcomes_total{outcome="failed"}', R)),
  ]) });

  return new EmbeddedScene({
    $timeRange: new SceneTimeRange({ from: 'now-1h', to: 'now' }),
    $variables: variables,
    controls: [new SceneTimePicker({ isOnCanvas: true }), new SceneRefreshPicker({ isOnCanvas: true, refresh: '', intervals: ['30s', '1m', '5m'] })],
    body: new SceneFlexLayout({ direction: 'column', children: [
      new SceneFlexItem({ body: header() }),
      kpis,
      new SceneFlexLayout({ direction: 'row', children: [lossTrend, revenueTrend] }),
      new SceneFlexItem({ body: lossModel }),
      corridors,
      new SceneFlexItem({ body: new AssumptionsEditor({}) }),
    ] }),
  });
}

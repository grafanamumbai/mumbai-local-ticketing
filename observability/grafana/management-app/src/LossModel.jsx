import React from 'react';
import { SceneObjectBase, sceneGraph } from '@grafana/scenes';
import { useTheme2 } from '@grafana/ui';
import { ASSUMPTIONS } from './assumptions';
import { lossBreakdown, makeOrBuy, inr, num } from './model';

function useAssumptions(model) {
  const out = {};
  for (const a of ASSUMPTIONS) {
    // fixed order, one hook per variable: re-renders when any assumption is edited
    const v = sceneGraph.lookupVariable(a.name, model);
    const value = v ? v.useState().value : a.value;
    const n = parseFloat(String(value).replace(/,/g, ''));
    out[a.name] = Number.isFinite(n) ? n : parseFloat(a.value);
  }
  return out;
}

function firstValue(frames, refId) {
  const f = (frames || []).find((s) => s.refId === refId);
  const field = f && f.fields.find((x) => x.type === 'number');
  if (!field) return 0;
  const vals = field.values;
  const v = Array.isArray(vals) ? vals[0] : (vals.get ? vals.get(0) : vals.toArray()[0]);
  return Number.isFinite(v) ? v : 0;
}

function styles(theme) {
  return {
    section: { background: theme.colors.background.primary, border: `1px solid ${theme.colors.border.weak}`,
      borderRadius: 4, padding: 16, marginBottom: 12 },
    h: { margin: '0 0 4px', fontSize: 18 },
    sub: { color: theme.colors.text.secondary, margin: '0 0 12px' },
    table: { width: '100%', borderCollapse: 'collapse', fontSize: 13 },
    th: { textAlign: 'left', padding: '6px 8px', borderBottom: `1px solid ${theme.colors.border.medium}`,
      color: theme.colors.text.secondary, fontWeight: 500 },
    td: { padding: '6px 8px', borderBottom: `1px solid ${theme.colors.border.weak}`, verticalAlign: 'top' },
    num: { textAlign: 'right', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' },
    total: { fontWeight: 600 },
    tag: (c) => ({ fontSize: 11, padding: '1px 6px', borderRadius: 8, background: c, color: '#fff' }),
    banner: (ok) => ({ padding: '10px 12px', borderRadius: 4, margin: '12px 0',
      background: ok ? theme.colors.success.transparent : theme.colors.warning.transparent,
      border: `1px solid ${ok ? theme.colors.success.border : theme.colors.warning.border}` }),
    note: { color: theme.colors.text.secondary, fontSize: 12, margin: '8px 0 0' },
  };
}

function LossModelRenderer({ model }) {
  const theme = useTheme2();
  const s = styles(theme);
  const a = useAssumptions(model);
  const { data } = sceneGraph.getData(model).useState();
  const frames = data && data.series;
  const c = {
    expired: firstValue(frames, 'EXP'), held: firstValue(frames, 'HELD'),
    refundInr: firstValue(frames, 'RINR'), refundN: firstValue(frames, 'RN'),
    notifFail: firstValue(frames, 'NF'), impairedMin: firstValue(frames, 'IMP'),
    confirmed: firstValue(frames, 'CONF'), failedPay: firstValue(frames, 'FAIL'),
  };
  const loss = lossBreakdown(c, a);
  const mb = makeOrBuy(c, a, loss);
  const loading = !data || data.state === 'Loading';

  const rows = [
    ['Lost ticket sales', `${num(loss.lostBookings)} holds lapsed unpaid above normal (${num(c.expired)} released by the expiry job − ${a.base_expiry}% of ${num(c.held)} holds)`,
      `× ₹${a.fare} fare`, loss.lostSales, 'incident', theme.colors.error.main],
    ['Fares refunded: paid, no ticket', `${num(c.refundN)} REFUND_REQUIRED cases`, 'fare returned', loss.refunds, 'incident', theme.colors.error.main],
    ['Refund handling', `${num(c.refundN)} cases`, `× ₹${a.refund_cost} per case`, loss.refundOps, 'incident', theme.colors.error.main],
    ['Support contacts: ticket message never sent', `${num(c.notifFail)} failed notifications × ${a.contact_rate}% contact rate`,
      `× ₹${a.contact_cost} per contact`, loss.support, 'chronic', theme.colors.warning.main],
  ];

  return (
    <div>
      <div style={s.section}>
        <h3 style={s.h}>Estimated loss in the selected period</h3>
        <p style={s.sub}>Measured counts × the assumptions below. Revenue booked: <b>{inr(loss.revenue)}</b> ·
          estimated loss <b>{inr(loss.total)}</b> ({num(loss.lossPct * 100, 1)}% of revenue at stake) ·
          {' '}{num(c.failedPay)} payment attempts failed (retries and abandonment are captured by the expiry line, not double counted).</p>
        <table style={s.table}><thead><tr>
          <th style={s.th}>Loss</th><th style={s.th}>Measured</th><th style={s.th}>Assumption</th>
          <th style={{ ...s.th, ...s.num }}>Estimate</th><th style={s.th}>Type</th></tr></thead>
          <tbody>
            {rows.map(([name, measured, assumption, value, type, color]) => (
              <tr key={name}><td style={s.td}>{name}</td><td style={s.td}>{measured}</td><td style={s.td}>{assumption}</td>
                <td style={{ ...s.td, ...s.num }}>{inr(value)}</td><td style={s.td}><span style={s.tag(color)}>{type}</span></td></tr>
            ))}
            <tr><td style={{ ...s.td, ...s.total }} colSpan={3}>Total estimated loss</td>
              <td style={{ ...s.td, ...s.num, ...s.total }}>{inr(loss.total)}</td><td style={s.td} /></tr>
          </tbody></table>
        <p style={s.note}><b>incident</b> = caused by a slow or failing payment gateway, avoidable with failover ·
          <b> chronic</b> = steady background loss (the notification service drops ~10% of messages by design), not fixed by gateway failover.</p>
      </div>

      <div style={s.section}>
        <h3 style={s.h}>Make or buy: payment-gateway downtime</h3>
        <p style={s.sub}>
          In this window the gateway was impaired (over 5% of charges failing) for <b>{num(c.impairedMin)} min</b>.
          Gateway-driven loss {inr(mb.gatewayLoss)} → <b>{inr(mb.perHour)} per impaired hour</b>.
          × {a.outage_hours} h/year × {a.scale}× traffic = expected downtime loss <b>{inr(mb.annualLoss)} / year</b>.
        </p>
        {c.impairedMin === 0 && !loading && (
          <div style={s.banner(false)}>No gateway impairment in the selected range, so there is no downtime loss to price.
            Pick a time range that contains an incident (for example the last chaos run).</div>)}
        <table style={s.table}><thead><tr>
          <th style={s.th}>Option</th><th style={s.th}>What it is</th><th style={{ ...s.th, ...s.num }}>Go-live</th>
          <th style={{ ...s.th, ...s.num }}>Year-1 cost</th><th style={{ ...s.th, ...s.num }}>Steady cost / year</th>
          <th style={{ ...s.th, ...s.num }}>{mb.H}-year total</th><th style={{ ...s.th, ...s.num }}>vs do nothing</th></tr></thead>
          <tbody>
            {mb.options.map((o) => (
              <tr key={o.key} style={o.key === mb.best.key ? { background: theme.colors.success.transparent } : undefined}>
                <td style={{ ...s.td, fontWeight: 600 }}>{o.name}{o.key === mb.best.key ? ' ✓' : ''}</td>
                <td style={s.td}>{o.what}</td>
                <td style={{ ...s.td, ...s.num }}>{o.key === 'nothing' ? '—' : `${o.months} mo`}</td>
                <td style={{ ...s.td, ...s.num }}>{inr(o.year1)}</td>
                <td style={{ ...s.td, ...s.num }}>{inr(o.steady)}</td>
                <td style={{ ...s.td, ...s.num }}>{inr(o.horizon)}</td>
                <td style={{ ...s.td, ...s.num, color: o.saving > 0 ? theme.colors.success.text : o.saving < 0 ? theme.colors.error.text : undefined }}>
                  {o.key === 'nothing' ? '—' : `${o.saving >= 0 ? 'saves ' : 'costs '}${inr(Math.abs(o.saving))}`}</td>
              </tr>))}
          </tbody></table>
        <div style={s.banner(mb.best.key !== 'nothing')}>
          <b>Recommendation: {mb.best.name}.</b>{' '}
          {mb.best.key === 'nothing'
            ? `At ${a.outage_hours} h/year of impairment the downtime loss does not cover either investment.`
            : `Lowest ${mb.H}-year total cost of ownership at the current assumptions.`}
          {' '}Buy pays off once downtime loss exceeds <b>{inr(mb.breakEven.buy)}/year</b>
          {' '}(≈ {num(mb.breakEvenHours.buy, 1)} h/year of impairment); Make once it exceeds <b>{inr(mb.breakEven.make)}/year</b>
          {' '}(≈ {num(mb.breakEvenHours.make, 1)} h/year){Number.isFinite(mb.makePaybackMonths)
            ? `, with the build paying back in ${num(mb.makePaybackMonths, 1)} months` : ''}.
        </div>
        <p style={s.note}>Costs = option cost + downtime loss still incurred (before go-live, and the share failover does not avoid).
          Ignores tax, discounting and benefits outside downtime (e.g. better rates from a second provider). Edit the assumptions below to test sensitivity.</p>
      </div>
    </div>
  );
}

export class LossModel extends SceneObjectBase {
  static Component = LossModelRenderer;
}

function AssumptionsRenderer({ model }) {
  const theme = useTheme2();
  const s = styles(theme);
  const groups = [...new Set(ASSUMPTIONS.map((a) => a.group))];
  return (
    <div style={s.section}>
      <h3 style={s.h}>Assumptions (edit to recalculate)</h3>
      <p style={s.sub}>Every ₹ figure on this page is a telemetry count × one of these. They are estimates for decision-making,
        not accounting figures. Edits apply until the page is reloaded; the defaults live in
        <code> observability/grafana/management-app/src/assumptions.js</code>.</p>
      <table style={s.table}><thead><tr>
        <th style={s.th}>Group</th><th style={s.th}>Assumption</th><th style={s.th}>Value</th><th style={s.th}>Unit</th><th style={s.th}>Why this default</th>
      </tr></thead><tbody>
        {groups.flatMap((g) => ASSUMPTIONS.filter((a) => a.group === g).map((a, i) => {
          const v = sceneGraph.lookupVariable(a.name, model);
          return (
            <tr key={a.name}>
              <td style={{ ...s.td, color: theme.colors.text.secondary }}>{i === 0 ? g : ''}</td>
              <td style={s.td}>{a.label}</td>
              <td style={{ ...s.td, width: 150 }}>{v ? <v.Component model={v} /> : a.value}</td>
              <td style={{ ...s.td, whiteSpace: 'nowrap' }}>{a.unit}</td>
              <td style={{ ...s.td, color: theme.colors.text.secondary }}>{a.why}</td>
            </tr>);
        }))}
      </tbody></table>
    </div>
  );
}

export class AssumptionsEditor extends SceneObjectBase {
  static Component = AssumptionsRenderer;
}

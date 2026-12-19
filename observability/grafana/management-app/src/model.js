// Pure loss and make-or-buy arithmetic, kept free of React so it can be checked with plain node.

export function lossBreakdown(c, a) {
  const lostBookings = Math.max(0, c.expired - (a.base_expiry / 100) * c.held);
  const rows = {
    lostSales: lostBookings * a.fare,
    refunds: c.refundInr,
    refundOps: c.refundN * a.refund_cost,
    support: c.notifFail * (a.contact_rate / 100) * a.contact_cost,
  };
  const total = rows.lostSales + rows.refunds + rows.refundOps + rows.support;
  const revenue = c.confirmed * a.fare;
  return { lostBookings, ...rows, total, revenue, lossPct: revenue + total > 0 ? total / (revenue + total) : 0 };
}

export function makeOrBuy(c, a, loss) {
  // Only the gateway-driven parts of the loss are avoidable by gateway failover.
  const gatewayLoss = loss.lostSales + loss.refunds + loss.refundOps;
  const impairedHours = c.impairedMin / 60;
  const perHour = impairedHours > 0 ? gatewayLoss / impairedHours : 0;
  const annualLoss = perHour * a.outage_hours * a.scale;
  const H = Math.max(1, a.make_life);

  const option = (key, name, what, fixedYear1, runPerYear, eff, months) => {
    const live = Math.min(12, Math.max(0, months)) / 12;
    const residual = annualLoss * (1 - eff / 100);
    const year1 = fixedYear1 + runPerYear * (1 - live) + annualLoss * live + residual * (1 - live);
    const steady = runPerYear + residual;
    const horizon = year1 + (H - 1) * steady;
    return { key, name, what, months, year1, steady, horizon, saving: annualLoss * H - horizon };
  };

  const options = [
    option('nothing', 'Do nothing', 'Keep one gateway and absorb downtime losses.', 0, 0, 0, 0),
    option('buy', 'Buy', 'Second payment gateway / orchestrator with automatic failover.',
      0, a.buy_cost, a.buy_eff, a.buy_months),
    option('make', 'Make', 'Build in-house failover: second gateway, health-checked routing, idempotent retries, refund reconciliation.',
      a.make_capex, a.make_opex, a.make_eff, a.make_months),
  ];
  // the buy subscription is paid for the whole first year, even before go-live
  options[1].year1 += a.buy_cost * (a.buy_months / 12);
  options[1].horizon = options[1].year1 + (H - 1) * options[1].steady;
  options[1].saving = annualLoss * H - options[1].horizon;

  const best = options.reduce((m, o) => (o.horizon < m.horizon ? o : m), options[0]);
  const breakEven = {
    buy: a.buy_eff > 0 ? a.buy_cost / (a.buy_eff / 100) : Infinity,
    make: a.make_eff > 0 ? (a.make_capex / H + a.make_opex) / (a.make_eff / 100) : Infinity,
  };
  const hoursFor = (loss) => (perHour * a.scale > 0 ? loss / (perHour * a.scale) : Infinity);
  const makeNetPerYear = annualLoss * (a.make_eff / 100) - a.make_opex;
  return {
    gatewayLoss, impairedHours, perHour, annualLoss, H, options, best, breakEven,
    breakEvenHours: { buy: hoursFor(breakEven.buy), make: hoursFor(breakEven.make) },
    makePaybackMonths: makeNetPerYear > 0 ? a.make_capex / (makeNetPerYear / 12) : Infinity,
  };
}

export const inr = (v) => (Number.isFinite(v)
  ? new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(v)
  : '—');
export const num = (v, d = 0) => (Number.isFinite(v)
  ? new Intl.NumberFormat('en-IN', { maximumFractionDigits: d }).format(v) : '—');

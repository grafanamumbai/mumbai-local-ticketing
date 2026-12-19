import { config, getBackendSrv } from '@grafana/runtime';
import { useCallback, useEffect, useState } from 'react';

export const appPath = '/a/monsoon-commuter-app';
export const localUrl = (path) => (config.appSubUrl || '') + path;
export const lines = { western: 'Western', central: 'Central', harbour: 'Harbour' };
export const scenarios = {
  commute: ['Normal commute', 'Hold a seat, pay once and check that the ticket is confirmed.'],
  refund: ['Paid without a ticket', 'Release this booking’s seat before payment. Check whether the approved fare requires a refund.'],
  replay: ['Double tap', 'Send the same payment twice and compare the two payment IDs.'],
  contention: ['Two riders, one seat', 'Try to book an already held seat, then cancel the original hold.']
};

export function explore(uid, query, range = {from:'now-30m', to:'now'}) {
  const pane = {datasource:uid, queries:[{refId:'A', datasource:{type:uid, uid}, ...query}], range};
  return localUrl('/explore?schemaVersion=1&panes=' + encodeURIComponent(JSON.stringify({a:pane})));
}

export function evidence(run) {
  const id = run.bookingId;
  const range = {
    from: String(Date.parse(run.startedAt) - 60000),
    to: run.finishedAt ? String(Date.parse(run.finishedAt) + 60000) : 'now'
  };
  return {
    trace: explore('tempo', {queryType:'traceql',query:'{ span.booking.id = "' + id + '" }'}, range),
    logs: explore('loki', {expr:'{service_name="booking-service"} | bookingId="' + id + '"'}, range)
  };
}

export const historyUrl = '/api/plugin-proxy/monsoon-commuter-app/history/runs';
export const startUrl = '/api/plugin-proxy/monsoon-commuter-app/simulate/runs';
export function useLive(path, interval) {
  const [value, setValue] = useState(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [updated, setUpdated] = useState(null);
  const refresh = useCallback(() => setRevision(n => n + 1), []);
  useEffect(() => {
    let active = true;
    let timer;
    async function read() {
      try {
        const data = await getBackendSrv().get(path);
        if (active) { setValue(data); setError(''); setUpdated(new Date()); }
      } catch (err) {
        if (active) setError(err?.data?.message || err.message || 'Request failed.');
      } finally {
        if (active) timer = setTimeout(read, interval);
      }
    }
    read();
    return () => { active = false; clearTimeout(timer); };
  }, [path, interval, revision]);
  return {value, error, updated, refresh};
}

export function runId() {
  // getRandomValues works on the plain-HTTP Azure demo URL as well as HTTPS.
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const h = Array.from(b, v => v.toString(16).padStart(2, '0')).join('');
  return [h.slice(0,8), h.slice(8,12), h.slice(12,16), h.slice(16,20), h.slice(20)].join('-');
}

import React from 'react';
import { explore, localUrl, useLive } from './api';

const rules = [
  ['paid-without-ticket','Paid without ticket (REFUND_REQUIRED)','One paid booking lost its seat in the last 5 minutes.','{ span.refund.required = true }'],
  ['gateway-slo-fast-burn','Payment gateway SLO fast burn (errors + timeouts)','More than 6% gateway failures in both windows, with at least 20 calls in 5 minutes.','{ resource.service.name = "payment-service" && status = error }'],
  ['gateway-latency-slo','Payment gateway p95 latency above 2s','At least 20 charges in 5 minutes, with sustained p95 above 2 seconds.','{ resource.service.name = "mock-gateway" && duration > 2s }'],
  ['hold-expiry-spike','High seat-hold expiry','More than 25% of holds expire, with at least 10 holds in 10 minutes.','{ name = "expiry_job.release_expired_holds" }'],
  ['notification-drops','Notification drops (booking confirmed, commuter not told)','More than 20% failed deliveries, with at least 20 attempts in 10 minutes.','{ resource.service.name = "notification-service" && span.http.status_code >= 500 }']
];
const rank = {firing:0, alerting:0, error:1, pending:2, unknown:3, missing:3, inactive:4, normal:4};
export function Alerts() {
  const live = useLive('/api/prometheus/grafana/api/v1/rules', 10000);
  const groups = live.value?.data?.groups;
  const evaluated = (groups || []).flatMap(g=>g.rules || []);
  const rows = rules.map(([id,name,detail,query])=>{
    const rule = evaluated.find(r=>r.uid===id || (r.name===name && r.labels?.team==='mumbai-local-sre'));
    const health = rule?.health?.toLowerCase();
    const state = live.error || !Array.isArray(groups) ? 'unknown' : !rule ? 'missing' :
      health === 'err' || health === 'error' ? 'error' : (rule.state || 'unknown').toLowerCase();
    return {id,name,detail,query,rule,state};
  }).sort((a,b)=>(rank[a.state]??3)-(rank[b.state]??3));
  return <section className="ms-view"><div className="ms-split"><div><h2>Alert desk</h2>
    <p>Live evaluation of the five Mumbai Local rules. Rules with active incidents appear first.</p></div>
    <button onClick={live.refresh}>Refresh alerts</button></div>
    {live.error && <p role="alert">Grafana alert evaluation is unavailable. {live.error}</p>}
    <p>{live.updated ? 'Last response at '+live.updated.toLocaleTimeString() : 'Waiting for Grafana…'}</p>
    <div className="ms-alerts">{rows.map(({id,name,detail,query,rule,state})=><article className="ms-card" key={id}>
      <div className="ms-split"><h3>{name}</h3><span className={'ms-pill '+state}>{state}</span></div>
      <p>{detail}</p>{rule?.lastError && <p>{rule.lastError}</p>}
      {(rule?.alerts || []).filter(a=>['pending','firing','alerting'].includes(a.state?.toLowerCase())).map((a,i)=><p key={i}>
        {a.labels?.route_corridor || 'All corridors'} · {a.state} · {a.annotations?.summary || name}</p>)}
      <div className="ms-links"><a href={localUrl('/alerting/grafana/'+id+'/view')}>Open rule ↗</a>
        <a href={explore('tempo',{queryType:'traceql',query})}>Inspect traces ↗</a></div>
    </article>)}</div></section>;
}

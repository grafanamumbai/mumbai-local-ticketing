import React, { useRef, useState } from 'react';
import { getBackendSrv } from '@grafana/runtime';
import { Link } from 'react-router-dom';
import { appPath, lines, scenarios, evidence, historyUrl, startUrl, useLive, runId } from './api';

export function Evidence({run}) {
  if (!run.bookingId) return null;
  const links = evidence(run);
  return <div className="ms-proof"><p>Booking <code>{run.bookingId}</code></p>
    {run.paymentId && <p>Payment <code>{run.paymentId}</code></p>}
    <div className="ms-links"><a href={links.trace}>Trace in Tempo ↗</a><a href={links.logs}>Logs in Loki ↗</a></div></div>;
}

export function Receipt({run}) {
  return <article className="ms-card"><div className="ms-split"><h3>{scenarios[run.scenario][0]}</h3>
    <span className={'ms-pill ' + run.state}>{run.state}</span></div>
    <p>{lines[run.corridor]} line · {new Date(run.startedAt).toLocaleTimeString()}</p>
    <div role="status">{run.summary || 'The runner is calling the ticketing services…'}</div>
    {run.refundInr != null && <p className="ms-money">₹{run.refundInr} requires refund</p>}
    <ol className="ms-steps">{run.steps.map((s,i) => <li key={i}><strong>{s.label}</strong>
      <span>HTTP {s.http} · {s.outcome} · {(s.elapsedMs/1000).toFixed(2)} s elapsed</span></li>)}</ol>
    <Evidence run={run}/></article>;
}

export function Simulation() {
  const history = useLive(historyUrl, 2000);
  const runs = history.value?.runs || [];
  const [scenario, setScenario] = useState('refund');
  const [corridor, setCorridor] = useState('central');
  const [selected, setSelected] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef(null);
  const active = runs.some(r => r.state === 'running');
  const chosen = runs.find(r => r.id === selected) || runs[0];

  async function start() {
    if (busy || active) return;
    setBusy(true); setError('');
    const key = scenario + corridor;
    if (pending.current?.key !== key) pending.current = {key, id:runId()};
    const id = pending.current.id;
    try {
      await getBackendSrv().post(startUrl, {scenario, corridor, id});
      setSelected(id); pending.current = null;
    } catch (err) {
      setError(err?.data?.message || 'Could not confirm launch. Retry to check the same request.');
    } finally { history.refresh(); setBusy(false); }
  }

  return <section className="ms-view"><h2>Simulation lab</h2>
    <p>Choose a corridor and run one booking through the live ticketing services.</p>
    <div className="ms-columns"><div className="ms-card"><fieldset><legend>Booking scenario</legend>
      {Object.entries(scenarios).map(([key,[title,detail]]) =>
        <label className={'ms-option ' + (key===scenario?'chosen':'')} key={key}>
          <input type="radio" name="scenario" value={key} checked={key===scenario} onChange={()=>setScenario(key)}/>
          <span><strong>{title}</strong><small>{detail}</small></span></label>)}</fieldset>
      <label className="ms-label">Rail corridor<select value={corridor} onChange={e=>setCorridor(e.target.value)}>
        {Object.entries(lines).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
      <button className="ms-primary" disabled={busy || active || !history.value || !!history.error} onClick={start}>
        {busy ? 'Starting…' : active ? 'Scenario in progress…' : 'Run scenario'}</button>
      {error && <p role="alert">{error}</p>}
    </div><div>{history.error && <p role="alert">Runner unavailable. {history.error}</p>}
      {chosen ? <><label className="ms-label">Run evidence<select value={chosen.id} onChange={e=>setSelected(e.target.value)}>
        {runs.map(r=><option key={r.id} value={r.id}>{new Date(r.startedAt).toLocaleTimeString()} · {scenarios[r.scenario][0]} · {lines[r.corridor]}</option>)}
      </select></label><Receipt run={chosen}/><div className="ms-links"><Link to={appPath+'/alerts'}>Check alert evaluation →</Link></div></>
      : <div className="ms-card"><h3>Run evidence</h3><p>{history.value ? 'Your first run will show its booking ID, HTTP outcomes and evidence links here.' : 'Connecting to the scenario runner…'}</p></div>}
    </div></div></section>;
}

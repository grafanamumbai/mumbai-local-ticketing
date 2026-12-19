import React, { useMemo } from 'react';
import { AppPlugin } from '@grafana/data';
import { Link, useLocation } from 'react-router-dom';
import { EmbeddedScene, SceneFlexItem, SceneFlexLayout, SceneQueryRunner, SceneRefreshPicker,
  SceneTimePicker, SceneTimeRange, SceneObjectBase, VizPanel } from '@grafana/scenes';
import { appPath, localUrl } from './api';
import { Simulation } from './Simulation';
import { Alerts } from './Alerts';
import { Story } from './Story';
import css from './console.css?inline';

const tabs = {overview:'Overview', alerts:'Alerts', story:'Story diagram', simulation:'Simulation'};
const prom = {type:'prometheus',uid:'prometheus'};
function panel(title, expr, options = {}) {
  const type = options.trend ? 'timeseries' : 'stat';
  return new SceneFlexItem({minHeight:options.trend ? 240 : 130, body:new VizPanel({
    title, pluginId:type, description:options.description,
    $data:new SceneQueryRunner({datasource:prom, queries:[{refId:'A',expr,
      instant:!options.trend,range:!!options.trend,legendFormat:options.legend || title}]}),
    options:options.trend ? {legend:{displayMode:'list', placement:'bottom', showLegend:true}} :
      {reduceOptions:{calcs:['lastNotNull'],values:false},graphMode:'none',colorMode:'value'},
    fieldConfig:{defaults:{unit:options.unit || 'short', decimals:options.decimals ?? 0,
      noValue:'No sample'},overrides:[]}
  })});
}
function overviewScene() {
  return new EmbeddedScene({
    $timeRange:new SceneTimeRange({from:'now-30m',to:'now'}),
    controls:[new SceneTimePicker({}), new SceneRefreshPicker({refresh:'15s',intervals:['15s','30s','1m']})],
    body:new SceneFlexLayout({direction:'column',children:[
      new SceneFlexLayout({direction:'row',wrap:'wrap',children:[
        panel('Confirmed tickets · 5 min','sum(increase(booking_transitions_total{status="CONFIRMED"}[5m]))',
          {description:'Estimated ticket confirmations across the three lines over the last five minutes.'}),
        panel('New refund exposure · 5 min','sum(increase(refund_required_inr_total[5m]))',
          {unit:'currencyINR',description:'Estimated newly affected fare over five minutes. This counter does not track refunds repaid.'}),
        panel('Gateway p95 · 5 min','histogram_quantile(0.95,sum by(le)(rate(http_server_duration_milliseconds_bucket{service="mock-gateway",http_target="/charge"}[5m])))',
          {unit:'ms',description:'95th percentile charge latency at the mock gateway.'})
      ]}),
      panel('Booking activity by line','sum by(route_corridor,status) (increase(booking_transitions_total[5m]))',
        {trend:true,legend:'{{route_corridor}} · {{status}}',description:'Booking state transitions in rolling five-minute windows.'}),
      panel('Gateway outcomes','sum by(outcome) (rate(gateway_calls_total[5m]))',
        {trend:true,legend:'{{outcome}}',unit:'reqps',decimals:2})
    ]})
  });
}

function Overview() {
  const scene = useMemo(overviewScene, []);
  return <section className="ms-view"><div className="ms-split"><div><h2>Corridor overview</h2>
    <p>Track confirmed tickets, fares requiring refunds and gateway latency across Mumbai Local.</p></div>
    <div className="ms-links"><a href={localUrl('/d/mumbai-local-business')}>Business dashboard ↗</a>
      <a href={localUrl('/d/mumbai-local-services')}>Service dashboard ↗</a></div></div>
    <scene.Component model={scene}/></section>;
}

const views = {overview:Overview, alerts:Alerts, story:Story, simulation:Simulation};
class ConsolePage extends SceneObjectBase {
  static Component = function Page({model}) {
    const View = views[model.useState().page];
    return <View/>;
  };
}

function Root() {
  const location = useLocation();
  const selected = location.pathname.replace(/\/+$/,'').split('/').pop();
  const tab = Object.hasOwn(tabs, selected) ? selected : 'overview';
  const scene = useMemo(()=>new ConsolePage({page:tab}), [tab]);
  return <main className="ms-console"><style>{css}</style>
    <header className="ms-banner"><div><div className="ms-brand">Monsoon Signals</div><h1>Mumbai Local operations</h1></div>
      <div className="ms-network" aria-label="Western, Central and Harbour lines">
        <span>Western</span><span>Central</span><span>Harbour</span></div></header>
    <nav className="ms-nav" aria-label="Operations views">{Object.entries(tabs).map(([key,label])=>
      <Link key={key} to={appPath+'/'+key} aria-current={key===tab?'page':undefined}>{label}</Link>)}</nav>
    <scene.Component model={scene}/></main>;
}

export const plugin = new AppPlugin().setRootPage(Root);

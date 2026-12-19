import React, {useState} from 'react';
import { Link } from 'react-router-dom';
import { appPath, historyUrl, useLive, scenarios } from './api';
import { Receipt } from './Simulation';

const endings = {
  confirmed:['Ticket issued','Seat confirmation succeeds. Booking marks the ticket CONFIRMED, then attempts notification.'],
  refund:['Refund required','Payment succeeds, but Seat rejects confirmation. Booking emits REFUND_REQUIRED with the fare and booking ID.'],
  retry:['Second tap','After confirmation, Booking replays the stored payment response when the commuter uses the same key.']
};
export function Story() {
  const [branch, setBranch] = useState('refund');
  const history = useLive(historyUrl, 5000);
  const scenario = {confirmed:'commute',refund:'refund',retry:'replay'}[branch];
  const run = history.value?.runs.find(r=>r.scenario===scenario && r.state==='verified');
  return <section className="ms-view"><h2>One fare, two outcomes</h2>
    <p>Follow the commuter from a seat hold to the moment a payment becomes a ticket or a refund.</p>
    <div className="ms-branches" role="group" aria-label="Story ending">{Object.entries(endings).map(([key,[name]])=>
      <button key={key} aria-pressed={branch===key} onClick={()=>setBranch(key)}>{name}</button>)}</div>
    <figure className="ms-map"><figcaption>Booking path · {endings[branch][0]}</figcaption>
      <ol className="ms-track">{[
        ['Booking service','A commuter asks for one seat.'],
        ['Seat service','A timed hold reserves the seat.'],
        ['Payment service','The mock gateway approves the fare.'],
        endings[branch]
      ].map(([name,desc],i)=><li key={i} className={i===3?'terminus '+branch:''}><i aria-hidden="true"></i><strong>{name}</strong><span>{desc}</span></li>)}</ol>
    </figure><h3>Evidence from the lab</h3>
    {history.error ? <p role="alert">Run history unavailable. {history.error}</p> : run ? <Receipt run={run}/> :
      <p>{history.value ? 'Run “'+scenarios[scenario][0]+'” to attach a verified booking to this path.' : 'Loading run history…'}</p>}
    <div className="ms-links"><Link to={appPath+'/simulation'}>Open simulation lab →</Link></div></section>;
}

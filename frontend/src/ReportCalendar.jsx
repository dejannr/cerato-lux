import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Calendar, Check, X} from '@untitledui/icons';

const localToday=()=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),d.getDate())};
const monthKey=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;
const dateKey=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const monthTitle=d=>new Intl.DateTimeFormat('sr-Latn-RS',{month:'long',year:'numeric'}).format(d);
const dateTitle=key=>new Intl.DateTimeFormat('sr-Latn-RS',{day:'numeric',month:'long',year:'numeric'}).format(new Date(`${key}T12:00:00`));

export default function ReportCalendar({request}){
 const today=useMemo(localToday,[]),[month,setMonth]=useState(()=>new Date(today.getFullYear(),today.getMonth(),1));
 const [payload,setPayload]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[selected,setSelected]=useState('');
 const requestId=useRef(0),closeRef=useRef(null);
 const load=useCallback(async()=>{const id=++requestId.current;setLoading(true);setError('');try{const result=await request(`/api/report-calendar?month=${monthKey(month)}`);if(id===requestId.current)setPayload(result)}catch(e){if(id===requestId.current){setError(e.message||'Kalendar nije mogao da se učita.');setPayload(null)}}finally{if(id===requestId.current)setLoading(false)}},[month,request]);
 useEffect(()=>{load()},[load]);
 useEffect(()=>{if(!selected)return;const previous=document.activeElement;const key=e=>{if(e.key==='Escape'){e.preventDefault();setSelected('')}};document.addEventListener('keydown',key);const oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden';requestAnimationFrame(()=>closeRef.current?.focus());return()=>{document.removeEventListener('keydown',key);document.body.style.overflow=oldOverflow;previous?.focus?.()}},[selected]);
 const first=new Date(month.getFullYear(),month.getMonth(),1),daysInMonth=new Date(month.getFullYear(),month.getMonth()+1,0).getDate(),offset=(first.getDay()+6)%7;
 const cells=[...Array(offset).fill(null),...Array.from({length:daysInMonth},(_,i)=>new Date(month.getFullYear(),month.getMonth(),i+1))];
 while(cells.length%7)cells.push(null);
 const goMonth=delta=>{setSelected('');setMonth(current=>new Date(current.getFullYear(),current.getMonth()+delta,1))};
 const details=selected?payload?.days?.[selected]:null;
 return <section className="report-calendar-card" aria-labelledby="report-calendar-title">
  <header className="report-calendar-head"><div><h2 id="report-calendar-title">Istorija izveštaja</h2></div><div className="report-calendar-month-nav"><button type="button" className="calendar-month-button" onClick={()=>goMonth(-1)} aria-label="Prethodni mesec">‹</button><strong aria-live="polite">{monthTitle(month)}</strong><button type="button" className="calendar-month-button" onClick={()=>goMonth(1)} disabled={month.getFullYear()===today.getFullYear()&&month.getMonth()===today.getMonth()} aria-label="Sledeći mesec">›</button></div></header>
  {loading?<div className="report-calendar-loading" role="status" aria-live="polite"><span className="calendar-spinner" aria-hidden="true"/>Učitavam kalendar…</div>:error?<div className="report-calendar-error" role="alert"><p>{error}</p><button type="button" className="btn secondary" onClick={load}>Pokušaj ponovo</button></div>:<div className="report-calendar-grid" role="grid" aria-label={`Kalendar izveštaja, ${monthTitle(month)}`}>
   <div className="calendar-week-row" role="row">{['Pon','Uto','Sre','Čet','Pet','Sub','Ned'].map((day,i)=><div className="calendar-weekday" role="columnheader" key={day} aria-label={['Ponedeljak','Utorak','Sreda','Četvrtak','Petak','Subota','Nedelja'][i]}>{day}</div>)}</div>
   {Array.from({length:cells.length/7},(_,week)=><div className="calendar-week-row" role="row" key={`week-${week}`}>{cells.slice(week*7,week*7+7).map((day,index)=>{if(!day)return <div className="calendar-day calendar-day-empty" role="gridcell" key={`empty-${week}-${index}`}/>;const key=dateKey(day),future=day>today,entry=payload?.days?.[key],active=selected===key;return <button type="button" role="gridcell" key={key} className={`calendar-day${future?' calendar-day-future':''}${active?' is-selected':''}${key===dateKey(today)?' is-today':''}`} disabled={future} aria-label={future?`${dateTitle(key)} Budući datum.`: `${dateTitle(key)} Poslatih izveštaja ${entry?.sent??0} od ${entry?.total??0}.`} aria-pressed={active} onClick={()=>setSelected(key)}><strong>{day.getDate()}</strong>{!future&&<span>{entry?.sent??0}/{entry?.total??0}</span>}</button>})}</div>)}
  </div>}
  {selected&&!loading&&!error&&<div className="calendar-dialog-backdrop" onClick={()=>setSelected('')}><section className="calendar-dialog" role="dialog" aria-modal="true" aria-labelledby="calendar-dialog-title" onClick={e=>e.stopPropagation()}><header className="calendar-dialog-head"><h3 id="calendar-dialog-title">{dateTitle(selected)}</h3><button ref={closeRef} type="button" className="calendar-dialog-close" onClick={()=>setSelected('')} aria-label="Zatvori pregled datuma"><X size={18}/></button></header><div className="calendar-dialog-list" aria-label="Status izveštaja po gradilištu">{details?.sites?.length?details.sites.map(site=><div className="calendar-site-status" key={site.site_id}><span>{site.site_name}</span><span className={`calendar-status-mark${site.sent?' sent':''}`} role="img" aria-label={site.sent?'Poslat':'Nije poslat'}>{site.sent?<Check size={13} aria-hidden="true"/>:<X size={13} aria-hidden="true"/>}</span></div>):<p className="calendar-no-sites">Nema aktivnih gradilišta za ovaj datum.</p>}</div></section></div>}
 </section>
}

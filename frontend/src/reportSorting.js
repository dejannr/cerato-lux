const timestamp=value=>{
 const parsed=Date.parse(value||'');
 return Number.isFinite(parsed)?parsed:0;
};
const idValue=report=>Number(report.id)||0;
const dateValue=report=>report.report_date||'';

/** Sorts report dates chronologically and uses creation time to break same-day ties. */
export function sortReports(reports,sort='newest'){
 const compareId=(a,b)=>idValue(b)-idValue(a);
 return [...reports].sort((a,b)=>{
  if(sort==='oldest')return dateValue(a).localeCompare(dateValue(b))||timestamp(a.created_at)-timestamp(b.created_at)||idValue(a)-idValue(b);
  if(sort==='updated')return timestamp(b.updated_at)-timestamp(a.updated_at)||dateValue(b).localeCompare(dateValue(a))||compareId(a,b);
  return dateValue(b).localeCompare(dateValue(a))||timestamp(b.created_at)-timestamp(a.created_at)||compareId(a,b);
 });
}

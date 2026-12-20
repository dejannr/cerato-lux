import {useEffect,useRef} from 'react';
import * as echarts from 'echarts/core';
import {BarChart,RadarChart} from 'echarts/charts';
import {GridComponent,RadarComponent,TooltipComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';

echarts.use([BarChart,RadarChart,GridComponent,RadarComponent,TooltipComponent,CanvasRenderer]);

function HomeCharts({reports}){
 const dailyRef=useRef(null),radarRef=useRef(null);
 useEffect(()=>{
  if(!dailyRef.current||!radarRef.current)return;
  const now=new Date(),dateKeys=[],dateLabels=[];
  for(let offset=13;offset>=0;offset--){const d=new Date(now.getFullYear(),now.getMonth(),now.getDate()-offset),key=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');dateKeys.push(key);dateLabels.push(d.toLocaleDateString('sr-Latn-RS',{day:'numeric',month:'short'}).replace(/\.$/,''))}
  const dateCounts=new Map(dateKeys.map(key=>[key,0]));
  const cutoff=new Date(now.getFullYear(),now.getMonth(),now.getDate()-13);
  const dayReports=Array(7).fill(0),dayWorkers=Array(7).fill(0);
  for(const report of reports){if(dateCounts.has(report.report_date))dateCounts.set(report.report_date,dateCounts.get(report.report_date)+1);const parsed=new Date(`${report.report_date}T12:00:00`);if(Number.isNaN(parsed.getTime())||parsed<cutoff)continue;const weekday=(parsed.getDay()+6)%7;dayReports[weekday]++;dayWorkers[weekday]+=Number(report.worker_count)||0}
  const dailyValues=dateKeys.map(key=>dateCounts.get(key)||0);
  const radarValues=dayWorkers.map((workers,index)=>dayReports[index]?Number((workers/dayReports[index]).toFixed(1)):0),radarMax=Math.max(1,Math.ceil(Math.max(...radarValues)*1.2));
  const text='#526257',line='#e3e9e3',green='#32714a';
  const daily=echarts.init(dailyRef.current),radar=echarts.init(radarRef.current);
  daily.setOption({animationDuration:450,textStyle:{fontFamily:'Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'},grid:{left:32,right:12,top:18,bottom:29,containLabel:false},tooltip:{trigger:'axis',backgroundColor:'#fff',borderColor:line,borderWidth:1,textStyle:{color:'#344238',fontSize:12},formatter:items=>`${items[0]?.axisValueLabel||''}<br/><strong>${items[0]?.value||0}</strong> ${items[0]?.value===1?'izveštaj':'izveštaja'}`},xAxis:{type:'category',data:dateLabels,axisTick:{show:false},axisLine:{lineStyle:{color:line}},axisLabel:{color:text,fontSize:10,interval:1,hideOverlap:true}},yAxis:{type:'value',minInterval:1,splitNumber:3,axisLabel:{color:'#829087',fontSize:10},axisLine:{show:false},axisTick:{show:false},splitLine:{lineStyle:{color:'#edf1ed',type:'dashed'}}},series:[{name:'Izveštaji',type:'bar',data:dailyValues,barMaxWidth:24,itemStyle:{color:green,borderRadius:[5,5,0,0]},emphasis:{itemStyle:{color:'#245b40'}}}]},true);
  radar.setOption({animationDuration:450,textStyle:{fontFamily:'Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'},tooltip:{trigger:'item',backgroundColor:'#fff',borderColor:line,borderWidth:1,textStyle:{color:'#344238',fontSize:12},formatter:item=>{const vals=item.value||[];return `<strong>Prosečan broj radnika</strong><br/>${vals.map((value,index)=>`${['Ponedeljak','Utorak','Sreda','Četvrtak','Petak','Subota','Nedelja'][index]}: ${value} ${value===1?'radnik':'radnika'}`).join('<br/>')}`}},radar:{center:['50%','50%'],radius:'68%',indicator:['Pon','Uto','Sre','Čet','Pet','Sub','Ned'].map(name=>({name,max:radarMax})),axisName:{color:text,fontSize:10},axisLine:{lineStyle:{color:'#dfe7df'}},splitLine:{lineStyle:{color:['#e8eee8','#e1e9e1','#d9e3d9','#d0ddd1'],width:1}},splitArea:{areaStyle:{color:['rgba(239,246,239,.32)','rgba(255,255,255,.55)']}}},series:[{type:'radar',name:'Prosečan broj radnika',symbol:'circle',symbolSize:5,lineStyle:{width:2.5,color:green},itemStyle:{color:green},areaStyle:{color:'rgba(50,113,74,.14)'},data:[{name:'Prosečan broj radnika',value:radarValues}]}]},true);
  if(!reports.length){daily.setOption({graphic:[{type:'text',left:'center',top:'middle',style:{text:'Podaci će se prikazati nakon prvih izveštaja',fill:'#87938a',fontSize:12,fontFamily:'Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'}}]});radar.setOption({graphic:[{type:'text',left:'center',top:'middle',style:{text:'Podaci će se prikazati nakon prvih izveštaja',fill:'#87938a',fontSize:12,fontFamily:'Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'}}]})}
  const resize=()=>{daily.resize();radar.resize()};const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(resize):null;if(observer){observer.observe(dailyRef.current);observer.observe(radarRef.current)}else window.addEventListener('resize',resize);
  return()=>{observer?.disconnect();if(!observer)window.removeEventListener('resize',resize);daily.dispose();radar.dispose()}
 },[reports]);
 return <section className="home-chart-grid" aria-label="Analitika izveštaja"><article className="home-chart-card"><header><div><h2>Dnevni izveštaji</h2><p>Broj objavljenih izveštaja u poslednjih 14 dana.</p></div><span className="chart-period">14 dana</span></header><div className="home-chart" ref={dailyRef} role="img" aria-label="Stubičasti grafikon broja izveštaja po danima tokom poslednjih 14 dana"/></article><article className="home-chart-card"><header><div><h2>Prosečan broj radnika</h2><p>Prosek radnika po izveštaju za svaki dan u nedelji.</p></div><span className="chart-period">14 dana</span></header><div className="home-chart home-radar-chart" ref={radarRef} role="img" aria-label="Radar grafikon prosečnog broja radnika po danu u nedelji tokom poslednjih 14 dana"/></article></section>
}
export default HomeCharts;

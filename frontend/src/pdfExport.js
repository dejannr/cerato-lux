import {jsPDF} from 'jspdf';
import regularFontUrl from './assets/fonts/DejaVuSans.ttf?url';
import boldFontUrl from './assets/fonts/DejaVuSans-Bold.ttf?url';
import logoUrl from './assets/luks-elektro-mark.png';

const API=import.meta.env.VITE_API_URL || (import.meta.env.BASE_URL?.startsWith('/preview/') ? new URL(import.meta.env.BASE_URL.replace(/^\/preview\//,'/preview-api/').replace(/\/$/,''),window.location.origin).toString().replace(/\/$/,'') : 'http://127.0.0.1:8000');
const ORANGE=[168,73,11], DARK=[37,51,42], MUTED=[105,119,108], BORDER=[221,229,222];
async function base64FromUrl(url){const response=await fetch(url,{credentials:'include'});if(!response.ok)throw new Error('PDF_RESOURCES_UNAVAILABLE');const bytes=new Uint8Array(await response.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(binary)}
async function dataUrlFromUrl(url){const response=await fetch(url,{credentials:'include'});if(!response.ok)throw new Error('PHOTO_UNAVAILABLE');const blob=await response.blob();return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob)})}
async function photoForPdf(url){
 const response=await fetch(url,{credentials:'include'});if(!response.ok)throw new Error('PHOTO_UNAVAILABLE');
 const blob=await response.blob();const objectUrl=URL.createObjectURL(blob);
 try{
  const image=await new Promise((resolve,reject)=>{const element=new Image();element.onload=()=>resolve(element);element.onerror=reject;element.src=objectUrl});
  const scale=Math.min(1,1600/Math.max(image.naturalWidth,image.naturalHeight));
  const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
  const context=canvas.getContext('2d');if(!context)throw new Error('CANVAS_UNAVAILABLE');context.fillStyle='#fff';context.fillRect(0,0,canvas.width,canvas.height);context.drawImage(image,0,0,canvas.width,canvas.height);
  return {data:canvas.toDataURL('image/jpeg',.82),width:canvas.width,height:canvas.height};
 }finally{URL.revokeObjectURL(objectUrl)}
}
const safeFilename=value=>(value||'izvestaj').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-zA-Z0-9-]+/g,'-').replace(/^-|-$/g,'').slice(0,60)||'izvestaj';

export async function makeReportPdf(reports,title='Izveštaji sa gradilišta'){
 if(!Array.isArray(reports)||reports.length===0)throw new Error('Nema izveštaja za izvoz.');
 const [regular,bold,logo]=await Promise.all([base64FromUrl(regularFontUrl),base64FromUrl(boldFontUrl),dataUrlFromUrl(logoUrl)]);
 const doc=new jsPDF({orientation:'portrait',unit:'mm',format:'a4',compress:true});
 doc.addFileToVFS('DejaVuSans.ttf',regular);doc.addFont('DejaVuSans.ttf','DejaVu','normal');doc.addFileToVFS('DejaVuSans-Bold.ttf',bold);doc.addFont('DejaVuSans-Bold.ttf','DejaVu','bold');
 const W=210,H=297,L=16,R=16,CONTENT=W-L-R;let y=16;
 const text=(value,x,top,{size=9,color=DARK,bold=false,width=CONTENT,line=1.45}={})=>{doc.setFont('DejaVu',bold?'bold':'normal');doc.setFontSize(size);doc.setTextColor(...color);const lines=doc.splitTextToSize(String(value??''),width);doc.text(lines,x,top+size*0.36,{lineHeightFactor:line});return lines.length*size*0.353*line};
 const check=(height=10)=>{if(y+height>H-17){doc.addPage();y=16;header('Nastavak izveštaja')}};
 const header=(label='TERENSKI DNEVNI IZVEŠTAJ')=>{const logoHeight=13,logoWidth=logoHeight*498/804,brandX=L+logoWidth+4;doc.addImage(logo,'PNG',L,y,logoWidth,logoHeight,undefined,'FAST');doc.setFont('DejaVu','bold');doc.setFontSize(12);doc.setTextColor(...DARK);doc.text('LUKS ELEKTRO',brandX,y+6);doc.setFont('DejaVu','normal');doc.setFontSize(7);doc.setTextColor(...MUTED);doc.text(label,brandX,y+10);doc.setFont('DejaVu','bold');doc.setFontSize(8);doc.setTextColor(...ORANGE);doc.text('IZVEŠTAJ SA GRADILIŠTA',W-R,y+6,{align:'right'});doc.setDrawColor(...ORANGE);doc.setLineWidth(.7);doc.line(L,y+17,W-R,y+17);y+=24};
 const paragraph=(value,{size=9,width=CONTENT,line=1.55,color=DARK}={})=>{const step=size*0.353*line;doc.setFont('DejaVu','normal');doc.setFontSize(size);doc.setTextColor(...color);const lines=doc.splitTextToSize(String(value??''),width);let index=0;while(index<lines.length){let available=Math.floor((H-19-y)/step);if(available<1){doc.addPage();y=16;header('Nastavak izveštaja');available=Math.floor((H-19-y)/step)}const pageLines=lines.slice(index,index+available);doc.text(pageLines,L,y+size*0.36,{lineHeightFactor:line});y+=pageLines.length*step;index+=pageLines.length;if(index<lines.length){doc.addPage();y=16;header('Nastavak izveštaja')}}};
 const section=(heading,content)=>{check(22);doc.setFont('DejaVu','bold');doc.setFontSize(10);doc.setTextColor(...ORANGE);doc.text(heading,L,y);y+=5;paragraph(content||'Nije uneto.');y+=5};
 const imageCache=new Map();
 for(let index=0;index<reports.length;index++){
  const report=reports[index];
  if(index){doc.addPage();y=16}
  header();
  const reportNumber=report.id??index+1,status=report.status==='sent'?'POSLAT':'NACRT';
  text(`DNEVNI IZVEŠTAJ  ·  BR. ${reportNumber}`,L,y,{size:8,color:MUTED,bold:true});
  doc.setFont('DejaVu','bold');doc.setFontSize(7);doc.setTextColor(...ORANGE);doc.setDrawColor(...BORDER);doc.roundedRect(W-R-27,y-4,27,7,3.5,3.5,'S');doc.text(status,W-R-13.5,y+.5,{align:'center'});y+=8;
  const titleHeight=text(report.site_name||'Gradilište',L,y,{size:17,bold:true,width:CONTENT,line:1.2});y+=titleHeight+2;
  text(`Datum izveštaja: ${new Intl.DateTimeFormat('sr-Latn-RS',{dateStyle:'long'}).format(new Date(`${report.report_date}T12:00:00`))}`,L,y,{size:9,color:MUTED});y+=9;
  text('OSNOVNI PODACI',L,y,{size:7,color:MUTED,bold:true});y+=3;
  const drawMetaRow=(items)=>{const top=y,cellW=CONTENT/items.length;doc.setDrawColor(...BORDER);doc.setLineWidth(.3);doc.line(L,top,W-R,top);const heights=[];items.forEach(([label,value],i)=>{const x=L+i*cellW+3;text(label,x,top+4,{size:6,color:MUTED,bold:true,width:cellW-8});heights.push(text(value,x,top+10,{size:8,bold:true,width:cellW-8,line:1.2}))});const rowHeight=Math.max(15,...heights.map(height=>height+12));items.forEach((_,i)=>{if(i)doc.line(L+i*cellW,top,L+i*cellW,top+rowHeight)});doc.line(L,top+rowHeight,W-R,top+rowHeight);y=top+rowHeight};
  drawMetaRow([['DATUM',new Intl.DateTimeFormat('sr-Latn-RS',{dateStyle:'long'}).format(new Date(`${report.report_date}T12:00:00`))],['LOKACIJA',report.site_address||'—']]);
  drawMetaRow([['AUTOR',report.author||'—'],['RADNICI',`${report.worker_count??0} ${report.worker_count===1?'radnik':'radnika'}`],['VOZILA',`${report.vehicle_count??0} ${report.vehicle_count===1?'vozilo':'vozila'}`]]);y+=7;
  section('Vremenski uslovi',report.weather||'Nisu uneti vremenski podaci.');
  section('Obavljeni radovi',report.work_description||'Opis radova nije unet.');
  section('Napomene',report.notes||'Nema napomena.');
  if(report.photos?.length){check(20);doc.setFont('DejaVu','bold');doc.setFontSize(10);doc.setTextColor(...ORANGE);doc.text(`Foto-dokumentacija (${report.photos.length})`,L,y);y+=7;
   for(let p=0;p<report.photos.length;p++){
    const photo=report.photos[p];const key=photo.url;
    try{if(p%2===0)check(57);if(!imageCache.has(key))imageCache.set(key,await photoForPdf(API+photo.url));const image=imageCache.get(key);const col=p%2,boxX=L+col*(CONTENT/2),boxY=y,boxW=CONTENT/2-6,boxH=44,scale=Math.min(boxW/image.width,boxH/image.height),imageW=image.width*scale,imageH=image.height*scale;doc.setDrawColor(...BORDER);doc.setFillColor(250,251,249);doc.roundedRect(boxX,boxY,boxW,boxH,1.5,1.5,'FD');doc.addImage(image.data,'JPEG',boxX+(boxW-imageW)/2,boxY+(boxH-imageH)/2,imageW,imageH,undefined,'FAST');text(photo.caption||`Fotografija ${p+1}`,boxX,boxY+48,{size:7,color:MUTED,width:boxW,line:1.2});if(p===report.photos.length-1||p%2===1)y=boxY+57}catch{ text(`Fotografija ${p+1} nije mogla da se učita.`,L,y,{size:8,color:MUTED});y+=8 }
   }
  }
 }
 const exportStamp=new Intl.DateTimeFormat('sr-Latn-RS',{dateStyle:'medium',timeStyle:'short'}).format(new Date()),totalPages=doc.getNumberOfPages();
 for(let page=1;page<=totalPages;page++){doc.setPage(page);doc.setDrawColor(...BORDER);doc.setLineWidth(.3);doc.line(L,H-14,W-R,H-14);doc.setFont('DejaVu','normal');doc.setFontSize(7);doc.setTextColor(...MUTED);doc.text(`Luks Elektro  ·  Terenski dnevnik  ·  Izvezeno ${exportStamp}`,L,H-9);doc.text(`Strana ${page} / ${totalPages}`,W-R,H-9,{align:'right'})}
 doc.setProperties({title,subject:'Terenski dnevni izveštaji',author:'Luks Elektro'});
 return doc.output('blob');
}

export async function exportReportPdf(reports,title='Izveštaji sa gradilišta',popup=null){
 const ios=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
 const standalone=window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone;
 try{
  const blob=await makeReportPdf(reports,title);const url=URL.createObjectURL(blob);
  const file=new File([blob],`${safeFilename(title)}.pdf`,{type:'application/pdf'});
  if((ios||standalone)&&navigator.canShare?.({files:[file]})&&navigator.share){
   try{await navigator.share({files:[file],title});if(popup&&!popup.closed)popup.close();return}
   catch(error){if(error?.name==='AbortError'){if(popup&&!popup.closed)popup.close();return}}
  }
  if(ios||standalone){if(popup&&!popup.closed){popup.location.replace(url);popup.document.title=file.name;return}}
  if(popup&&!popup.closed)popup.close();
  const anchor=document.createElement('a');anchor.href=url;anchor.download=file.name;anchor.rel='noopener';document.body.appendChild(anchor);anchor.click();anchor.remove();
  window.setTimeout(()=>URL.revokeObjectURL(url),60_000);
 }catch(error){if(popup&&!popup.closed)popup.close();throw error}
}

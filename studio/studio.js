/* SPDX-License-Identifier: AGPL-3.0-or-later */
'use strict';
const paths={
 bookmark:'M6 3h12v18l-6-4-6 4z',
 layers:'M12 3 2 8l10 5 10-5-10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
 target:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 1v6m0 10v6M1 12h6m10 0h6M11 12h2',
 history:'M3 4v5h5M3 9a9 9 0 1 1 .9 8M12 7v5l3 2',
 printer:'M6 8V3h12v5M6 17H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v7H6zM17 11h1',
 down:'m6 9 6 6 6-6',left:'m15 6-6 6 6 6',right:'m9 6 6 6-6 6',arrow:'M4 12h16m-6-6 6 6-6 6',check:'m5 12 4 4L19 6',
 expand:'M8 3H3v5m13-5h5v5M3 16v5h5m8 0h5v-5',fit:'M8 3v5H3m13-5v5h5M3 16h5v5m8 0v-5h5',
 folder:'M3 18V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2M3 19l3-9h16l-3 10H4z',
 file:'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 13h8M8 17h5',
 ruler:'M2 16 16 2l6 6L8 22ZM6 12l3 3m0-6 2 2m1-5 3 3m0-6 2 2',
 minus:'M5 12h14',plus:'M5 12h14m-7-7v14',x:'M5 5l14 14M19 5 5 19',
 reset:'M3 4v6h6M3 10a9 9 0 1 1 2 8',sort:'M7 4v16m-4-4 4 4 4-4M17 20V4m-4 4 4-4 4 4',
 sheet:'M5 2h14v20H5zM8 6h8M8 18h8',drop:'M12 2C10 6 5 10 5 15a7 7 0 0 0 14 0c0-5-5-9-7-13Z',
 lock:'M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3M12 15v2',
 sliders:'M3 6h4m4 0h10M3 12h11m4 0h3M3 18h4m4 0h10M7 4h4v4H7zm7 6h4v4h-4zm-7 6h4v4H7z',
};
const $=id=>document.getElementById(id);
const icon=name=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[name]+'"/></svg>';
document.querySelectorAll('[data-i]').forEach(el=>el.outerHTML=icon(el.dataset.i));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const value=id=>$(id).value;
const text=(id,t)=>$(id).textContent=t;
const show=(id,on)=>$(id).hidden=!on;
const mm=x=>Number(x.toFixed(3));
const dimensions=s=>s.map(mm).join(' × ')+' mm';
const defaults={dpi:720,direction:'bi',batch:'auto',dither:'EvenTone',box:'media',position:'',rotate:0,'offset-x':0,'offset-y':0,
 'x-correction':100,'y-correction':100,marks:false,tone:'continuous',threshold:160,'black-point':0,gamma:1,contrast:1,brightness:0};
let advanced={...defaults},doc=null,page=1,range='current',quality='smooth',zoom=1,size=[210,297],imageURL,serial=0,printerHost='',printerPort=9100,notice,timeout,task=0;
const dialog=$('dialog');
const active=(id,key)=>$(id).querySelectorAll('button').forEach(b=>{
 b.classList.toggle('active',b.dataset.key===key);b.setAttribute('aria-pressed',b.dataset.key===key)
});
function toast(message){
 clearTimeout(notice);text('toast',message);show('toast',true);
 notice=setTimeout(()=>show('toast',false),4200)
}
async function request(url,body){
 const options=body?{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'1'},body:JSON.stringify(body)}:{};
 const res=await fetch(url,options);
 const data=await res.json();
 if(!res.ok)throw Error(data.error||'Request failed. Reopen Pigment.');
 return data
}
function modal(title,html,actions=[],wide=false,locked=false){
 show('toast',false);text('title',title);$('content').innerHTML=html;$('content').scrollTop=0;
 $('actions').replaceChildren();dialog.classList.toggle('wide',wide);show('close',!locked);
 dialog.oncancel=e=>{if(locked)e.preventDefault()};
 for(const [label,fn,primary] of actions){
  const b=document.createElement('button');b.textContent=label;b.className=primary?'primary':'outline';
  b.onclick=async()=>{try{await fn()}catch(e){errorBox(e.message)}};
  $('actions').append(b)
 }
 if(!dialog.open)dialog.showModal()
}
function close(){dialog.close()}
$('close').onclick=close;
function errorBox(message){modal('Please check this job','<p>'+esc(message)+'</p>',[['Back to studio',close,true]])}
function parsePages(){
 if(!doc)return [];
 let pages=[];
 if(range==='current')pages=[page];
 else if(range==='all')pages=Array.from({length:doc.count},(_,i)=>i+1);
 else{
  for(const part of value('ranges').replace(/[–—]/g,'-').split(',')){
   const m=part.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
   if(!m)return [];
   const start=Number(m[1]),end=Number(m[2]||m[1]);
   if(start<1||end<start||end>doc.count)return [];
   for(let i=start;i<=end;i++)pages.push(i)
  }
  pages=[...new Set(pages)]
 }
 return pages
}
function filtered(){
 const mode=value('subset');
 return parsePages().filter(n=>mode==='all'||n%2===(mode==='odd'?1:0))
}
function update(){
 active('range',range);active('quality',quality);
 show('ranges',range==='custom');show('customSize',value('paper')==='custom');
 $('width').disabled=$('height').disabled=value('paper')!=='custom';
 const selected=new Set(filtered());
 document.querySelectorAll('.thumb').forEach((el,i)=>{
  el.classList.toggle('current',i+1===page);
  el.querySelector('.tick').classList.toggle('on',selected.has(i+1));
  el.querySelector('.tick').setAttribute('aria-pressed',selected.has(i+1));
 });
 const count=selected.size*Number(value('copies'));
 text('sheets',!doc?'No PDF':!selected.size?'Check pages':!$('copies').validity.valid?'Check copies':count+' sheet'+(count===1?'':'s'));
 text('scale',advanced['x-correction']==100&&advanced['y-correction']==100?'100%':'Calibrated');
 text('amount',value('ink')+'%');$('ink').style.setProperty('--pct',value('ink')+'%');
 $('review').disabled=!doc;
 $('prev').disabled=page<=1;$('next').disabled=!doc||page>=doc.count;
 text('selectAll',range==='all'?'Current':'Select all');
 $('order').classList.toggle('selected',value('subset')!=='all'||$('reverse').checked||!$('collate').checked);
}
function fit(){
 const st=$('stage'),art=$('art');
 const unit=Math.min((st.clientWidth-104)/size[0],(st.clientHeight-71)/size[1])*zoom;
 art.style.width=Math.max(1,size[0]*unit)+'px';art.style.height=Math.max(1,size[1]*unit)+'px';
 art.style.setProperty('--height',size[1]*unit+'px');
 const labels=document.querySelectorAll('.dim span');
 labels[0].textContent=mm(size[0])+' mm';labels[1].textContent=mm(size[1])+' mm';
 text('zoom',Math.round(zoom*100)+'%');$('out').disabled=zoom<=.5;$('in').disabled=zoom>=4;
}
new ResizeObserver(fit).observe($('stage'));
function setZoom(z){
 const detail=zoom>1.5;zoom=Math.max(.5,Math.min(4,z));fit();
 const st=$('stage');st.scrollLeft=(st.scrollWidth-st.clientWidth)/2;st.scrollTop=(st.scrollHeight-st.clientHeight)/2;
 if(detail!==(zoom>1.5))loadPreview()
}
async function loadPreview(){
 if(!doc)return;
 const token=++serial;
 $('image').style.visibility='hidden';
 try{
  const resp=await fetch('pdf/'+doc.id+'/'+page+'/'+advanced.box+'/'+(zoom>1.5?'detail':'view'));
  if(!resp.ok)throw Error((await resp.json()).error);
  const blob=await resp.blob();if(token!==serial)return;
  size=JSON.parse(resp.headers.get('X-Size'));
  if(advanced.rotate%180)size.reverse();
  fit();
  if(imageURL)URL.revokeObjectURL(imageURL);
  imageURL=URL.createObjectURL(blob);
  const img=$('image');img.src=imageURL;img.style.visibility='';
  img.style.transform='rotate('+advanced.rotate+'deg)';
  if(advanced.rotate%180)img.style.transform+=' scale('+Math.max(size[0]/size[1],size[1]/size[0])+')';
 }catch(e){if(token===serial)toast(e.message)}
}
function go(n){
 if(!doc)return;
 page=Math.min(doc.count,Math.max(1,Math.floor(Number(n)||1)));$('page').value=page;
 update();loadPreview();document.querySelector('.thumb.current')?.scrollIntoView({block:'nearest'})
}
function openDocument(info,initial=1){
 doc=info;range='current';zoom=1;$('ranges').value='';$('subset').value='all';
 show('empty',!doc);show('stage',!!doc);document.querySelector('.zoom').hidden=!doc;
 $('thumbs').replaceChildren();$('selectAll').disabled=!doc;
 if(!doc){update();return}
 text('filename',doc.name);$('filename').title=doc.name;text('count',doc.count+' page'+(doc.count===1?'':'s'));
 text('total','/ '+doc.count);$('page').max=doc.count;
 for(let i=1;i<=doc.count;i++){
  const holder=document.createElement('div');holder.className='thumb';
  holder.innerHTML='<button class="tile" title="View page '+i+'"><img loading="lazy" alt="Page '+i+'" src="pdf/'+doc.id+'/'+i+'/crop/thumb"></button><button class="tick" title="Toggle page '+i+' in selection">'+icon('check')+'</button><small>'+i+'</small>';
  holder.firstChild.onclick=e=>{if(e.shiftKey||e.metaKey||e.ctrlKey)toggle(i,e.shiftKey);else go(i)};
  holder.querySelector('.tick').onclick=e=>toggle(i,e.shiftKey);
  $('thumbs').append(holder)
 }
 go(initial)
}
function toggle(n,shift){
 const selected=new Set(parsePages());
 if(shift)for(let i=Math.min(page,n);i<=Math.max(page,n);i++)selected.add(i);
 else if(selected.has(n))selected.delete(n);else selected.add(n);
 range='custom';$('ranges').value=[...selected].sort((a,b)=>a-b).join(', ');update()
}
async function upload(file){
 if(!file)return;
 try{
  if(file.size>512*1024*1024)throw Error('Choose a PDF up to 512 MB.');
  toast('Opening '+file.name+'…');
  const res=await fetch('upload',{method:'POST',body:file,headers:{'X-Name':encodeURIComponent(file.name),'X-Studio':'1'}});
  const data=await res.json();if(!res.ok)throw Error(data.error);
  show('toast',false);openDocument(data);
 }catch(e){errorBox(e.message)}
 $('upload').value=''
}
$('upload').onchange=e=>upload(e.target.files[0]);
$('open').onclick=$('browse').onclick=()=>$('upload').click();
document.ondragover=e=>{e.preventDefault();if(!dialog.open)show('dropzone',true)};
document.ondragleave=e=>{if(!e.relatedTarget)show('dropzone',false)};
document.ondrop=e=>{e.preventDefault();show('dropzone',false);if(!dialog.open)upload(e.dataTransfer.files[0])};
$('range').onclick=e=>{if(!e.target.dataset.key)return;range=e.target.dataset.key;update();if(range==='custom')$('ranges').focus()};
$('quality').onclick=e=>{if(e.target.dataset.key){quality=e.target.dataset.key;update()}};
$('controls').oninput=update;$('controls').onchange=update;$('controls').onsubmit=e=>e.preventDefault();
$('selectAll').onclick=()=>{range=range==='all'?'current':'all';update()};
$('order').onclick=()=>show('ordering',$('ordering').hidden);
$('less').onclick=()=>{$('copies').stepDown();update()};$('more').onclick=()=>{$('copies').stepUp();update()};
$('prev').onclick=()=>go(page-1);$('next').onclick=()=>go(page+1);
$('page').onchange=()=>go(value('page'));$('page').onkeydown=e=>{if(e.key==='Enter')$('page').blur()};
$('out').onclick=()=>setZoom(zoom-.25);$('in').onclick=()=>setZoom(zoom+.25);
$('zoom').onclick=$('fitView').onclick=()=>setZoom(1);
$('image').ondblclick=()=>setZoom(zoom===1?2:1);
$('guides').onclick=()=>{$('guides').classList.toggle('selected');$('art').classList.toggle('noGuides')};
$('expand').onclick=()=>{const f=document.body.classList.toggle('focus');$('expand').innerHTML=icon(f?'fit':'expand');$('expand').title=f?'Exit focus':'Focus preview'};
$('workspace').onclick=()=>{if(document.body.classList.contains('focus'))$('expand').click();else setZoom(1)};
$('reset').onclick=()=>{
 $('controls').reset();range='current';quality='smooth';advanced={...defaults};show('ordering',false);
 update();loadPreview();toast('Print settings reset')
};
document.addEventListener('keydown',e=>{
 if(dialog.open){if((e.metaKey||e.ctrlKey)&&e.key==='p')e.preventDefault();return}
 if(e.metaKey||e.ctrlKey){
  if(e.key==='o'||e.key==='p'){e.preventDefault();$(e.key==='o'?'open':'review').click()}
  return
 }
 if(['INPUT','SELECT'].includes(e.target.tagName))return;
 if(e.key==='ArrowRight')go(page+1);if(e.key==='ArrowLeft')go(page-1);
 if(e.key==='Escape'&&document.body.classList.contains('focus'))$('expand').click();
});
const pair=(a,b)=>'<div class="pair">'+a+b+'</div>';
function field(name,label,choices,min,max,step='any'){
 const v=advanced[name],id='adv-'+name;
 const control=choices?'<select id="'+id+'">'+Object.entries(choices).map(([key,title])=>'<option value="'+key+'"'+(String(v)===key?' selected':'')+'>'+title+'</option>').join('')+'</select>':
 '<input id="'+id+'" type="number" required value="'+v+'" min="'+min+'" max="'+max+'" step="'+step+'">';
 return '<label>'+label+control+'</label>'
}
$('advanced').onclick=()=>{
 const form=()=>'<h3>Print engine</h3>'+
 pair(field('dpi','Resolution',{720:'720 DPI',360:'360 DPI'}),field('direction','Head direction',{bi:'Bidirectional',uni:'Unidirectional'}))+
 field('dither','Halftoning',Object.fromEntries(['EvenTone','HybridEvenTone','Ordered','Adaptive','VeryFast'].map(k=>[k,k])))+
 field('batch','Multiple sheets',{auto:'Combine compatible sheets',separate:'Separate job per sheet'})+
 '<p>Combine consecutive sheets with matching printer settings. Choose separate jobs if you notice feed or drying issues.</p>'+
 '<h3>Layout &amp; cutting</h3>'+
 pair(field('box','PDF boundary',{media:'Media box',crop:'Crop box',trim:'Trim box',bleed:'Bleed box'}),field('rotate','Rotate clockwise',{0:'0°',90:'90°',180:'180°',270:'270°'}))+
 field('position','Placement',{'':'Automatic','sheet-origin':'Sheet origin','top-left':'Top left',center:'Centered'})+
 pair(field('offset-x','X offset (mm)',null,-2000,2000),field('offset-y','Y offset (mm)',null,-2000,2000))+
 '<label class="check"><input id="adv-marks" type="checkbox" '+(advanced.marks?'checked':'')+'>Add external cutting crosses</label>'+
 '<h3>Physical calibration</h3><p>Leave both at 100% unless you measured a consistent error on this stock and feeder. Adjustments change the rendered dimensions.</p>'+
 pair(field('x-correction','X correction (%)',null,90,110),field('y-correction','Y correction (%)',null,90,110))+
 '<h3>Black &amp; tone</h3>'+
 pair(field('tone','Tone mapping',{continuous:'Continuous',threshold:'Threshold',dither:'Dither'}),field('threshold','Threshold level',null,1,255,1))+
 pair(field('black-point','Black point (0–64)',null,0,64,1),field('gamma','Gamma',null,.1,10))+
 pair(field('contrast','Contrast',null,0,5),field('brightness','Brightness',null,-100,100));
 modal('Advanced settings',form(),[['Cancel',close],['Apply settings',()=>{
  const values={};
  for(const [key,def] of Object.entries(defaults)){
   const el=$('adv-'+key);if(!el.reportValidity())return;
   values[key]=typeof def==='number'?Number(el.value):typeof def==='boolean'?el.checked:el.value
  }
  advanced=values;close();update();loadPreview();toast('Settings applied. Review to see the rendered sheet.')
 },true]])
};
function settings(chart){
 const o={...advanced,paper:value('paper')==='custom'?value('width')+'x'+value('height')+'mm':value('paper'),
  quality,media:value('media'),feeder:value('feeder'),ink:Number(value('ink'))/100};
 if(!o.position)delete o.position;
 if(chart){
  o[chart]=true;
  for(const k of ['box','rotate','marks','offset-x','offset-y','tone','gamma','threshold','black-point','contrast','brightness','position'])delete o[k];
  if(chart!=='calibration'){delete o['x-correction'];delete o['y-correction']}
 }else Object.assign(o,{pages:range==='all'?'all':parsePages().join(','),copies:Number(value('copies')),subset:value('subset'),collate:$('collate').checked,reverse:$('reverse').checked});
 if(value('borders')==='white')o[chart?'borderless':'white-margins']=!chart;
 if(value('borders')==='borderless')o.borderless=true;
 if(value('borders')==='standard'){o.borderless=false;o['white-margins']=false}
 return o
}
const feederLabels=Object.fromEntries([...$('feeder').options].map(o=>[o.value,o.text]));
const modes={standard:'Standard',white_margins:'White margins',borderless:'Borderless'};
const row=(a,b)=>'<div class="row"><span>'+esc(a)+'</span><strong>'+esc(b)+'</strong></div>';
function printerDialog(){
 modal('Printer connection',
 '<div class="status">'+icon('printer')+'Epson L8180 · Direct printing</div>'+
 '<p>Find the printer IP address on its network status screen. Connect the Mac and printer to the same trusted network.</p>'+
 '<label>Printer hostname or IP<input id="printerHost" autocomplete="off" placeholder="e.g. 192.168.1.10" value="'+esc(printerHost)+'"></label>'+
 '<label>Raw TCP port<input id="printerPort" type="number" min="1" max="65535" step="1" value="'+printerPort+'"></label>'+
 '<p>Port 9100 is the usual raw printing port. All print jobs require a final review.</p>',[['Cancel',close],['Save printer',async()=>{
  if(!$('printerPort').reportValidity())return;
  const config=await request('printer',{host:value('printerHost').trim(),port:Number(value('printerPort'))});
  printerHost=config.host;printerPort=config.port;close();toast('Printer saved')
 },true]])
}
$('printer').onclick=printerDialog;
$('calibrate').onclick=()=>{
 const options=[['ruler','Size calibration','Measure the one-inch square and 100 mm rulers.','calibration'],['drop','Ink density','Compare five raw black levels up to '+value('ink')+'%.','test-chart'],['layers','Edge uniformity','Compare identical swatches at both ends and the center of A4.','edge-test']];
 modal('Calibration tools','<p>Prepare one test sheet using the current paper, feeder, quality and ink settings. Choose Borderless in Print settings to test that mode.</p>'+
 options.map(([i,t,d,key])=>'<button class="choice" id="'+key+'">'+icon(i)+'<span><b>'+t+'</b><small>'+d+'</small></span>'+icon('right')+'</button>').join('')+
 '<h3>Calculate size correction</h3><p>Measure the 100 mm rulers from line center to line center after drying. Apply only for this paper and print mode.</p>'+
 pair('<label>Measured X (mm)<input id="measureX" type="number" min="80" max="120" step="any" required></label>','<label>Measured Y (mm)<input id="measureY" type="number" min="80" max="120" step="any" required></label>')+'<div class="small" id="result"></div>',
 [['Cancel',close],['Apply correction',()=>{
  const values=calculate();
  if(!values)return;
  [advanced['x-correction'],advanced['y-correction']]=values;update();close();toast('Correction applied. Verify with a fresh chart.')
 },true]]);
 function calculate(){
  const values=['measureX','measureY'].map((id,i)=>Number((100*advanced[i?'y-correction':'x-correction']/Number(value(id))).toFixed(6)));
  if(values.some(x=>!Number.isFinite(x)||x<90||x>110)){text('result','Enter both measurements. Corrections must be 90–110%.');return}
  text('result','New settings · X '+values[0]+'%   Y '+values[1]+'%');return values
 }
 $('measureX').oninput=$('measureY').oninput=calculate;
 for(const [,,,key] of options)$(key).onclick=()=>prepare(key)
};
const statusLabels={prepared:'Prepared',transmitted_output_unverified:'Sent to printer',preparing:'Preparation incomplete',transmitting:'Transmission unverified',preparation_failed_nothing_sent:'Preparation failed',transmission_failed_partial_job_possible:'Transmission failed'};
function proofURL(job,entry){return 'proof/'+encodeURIComponent(job.id)+'/'+encodeURIComponent(entry.preview)}
$('history').onclick=async()=>{
 try{
  const jobs=await request('history');
  modal('Job history',jobs.length?'<p>Recent local jobs, including files prepared from the command line. Sent jobs still require physical verification.</p>'+
   jobs.map((j,i)=>'<button class="historyRow" id="job'+i+'">'+(j.pages[0]?.preview?'<img loading="lazy" src="'+proofURL(j,j.pages[0])+'" alt="">':'')+
   '<span><b>'+esc(j.name)+'</b><small>'+esc(new Date(j.date).toLocaleString())+' · '+esc(j.paper)+' · '+j.sheets+(j.sheets===1?' sheet':' sheets')+'</small><small>'+esc(statusLabels[j.status]||j.status)+'</small></span>'+icon('right')+'</button>').join(''):'<p>Your prepared and sent jobs will appear here.</p>');
  jobs.forEach((j,i)=>$('job'+i).onclick=()=>proof(j,0,true))
 }catch(e){errorBox(e.message)}
};
function proof(job,index=0,history=false){
 const e=job.pages[index],c=job.controls,extra=c.x_correction!==100||c.y_correction!==100;
 const actions=history?[['Back',()=>$('history').click()]]:[['Edit settings',close]];
 actions.push(['Show in Finder',()=>request('reveal',{id:job.id})]);
 if(!history)actions.push(c.host?['Print '+job.sheets+(job.sheets===1?' sheet':' sheets'),()=>send(job),true]:['Configure printer',printerDialog,true]);
 const audited=job.pages.every(p=>p.channels.join(',')==='0');
 const borders=job.pages.filter(p=>p.mode==='borderless').length;
 const zones=job.pages.filter(p=>p.zones.length).length;
 modal(history?'Job details':'Review print',
 '<div class="proof"><div class="proofImage">'+
 (e.preview?'<img id="proofImage" src="'+proofURL(job,e)+'" alt="Prepared sheet">':'Preview unavailable')+
 (job.pages.length>1?'<div class="row"><button id="backPage" title="Previous sheet">'+icon('left')+'</button><span class="small">'+(index+1)+' / '+job.pages.length+'</span><button id="nextPage" title="Next sheet">'+icon('right')+'</button></div>':'')+
 '</div><div class="details"><h3>'+esc(job.name)+'</h3>'+
 (audited?'<div class="status">'+icon('check')+'Pigment black only · Channel 0 verified</div>':'')+
 (history?row('Status',statusLabels[job.status]||job.status):'')+
 row('Printer',c.host?c.host+' · '+c.port:'Not configured')+row('Pages',job.pages.map(p=>p.number||'Chart').join(', '))+
 row('Copies × pages',c.copies+' × '+job.pages.length+' = '+job.sheets+(job.sheets===1?' sheet':' sheets'))+
 (job.batch?row('Printer jobs',job.batch.jobs+' · '+(c.batch==='separate'?'Separate sheets':job.batch.jobs===1&&job.sheets>1?'Combined':'Automatic')):'')+
 (job.seconds?row('Preparation',job.seconds.toFixed(1)+' s'):'')+
 row('Paper',job.paper+' · '+(c.media||'plain'))+row('Feeder',feederLabels[job.feeder]||job.feeder)+
 row('Quality',(c.quality||'standard')+' · '+c.dpi+' DPI · '+(c.direction==='bi'?'Bidirectional':'Unidirectional'))+row('Black drive',Math.round(c.max_ink*100)+'%')+
 '<h3>'+esc(e.number?'Page '+e.number:'Test sheet')+'</h3>'+
 row('Margins',modes[e.mode]||'Legacy')+row('Artwork',dimensions(e.size))+row('Origin',dimensions(e.origin))+
 row('Scale',extra?c.x_correction+'% × '+c.y_correction+'%':'100% · Actual size')+
 '</div></div>'+
 (job.batch?.jobs>1&&c.batch==='auto'?'<p>'+ (job.feeder==='rear-slot'?'The rear feed slot takes one sheet at a time.':'Printer setup changes between pages. Each group keeps its own margins and the selected print order.')+'</p>':'')+
 (extra?'<div class="note">Physical calibration is active. Verify dimensions before cutting.</div>':'')+
 (borders?'<div class="note">'+borders+(borders===1?' page uses':' pages use')+' borderless without expansion. '+(zones?'Ink reaches a reduced-quality edge zone on '+zones+(zones===1?' page.':' pages.'):'')+'</div>':'')+
 '<p>Check the loaded stock and sheet size. Preview shows placement. Verify physical dimensions and ink density on a sample before cutting.</p>',actions,true);
 if($('proofImage'))$('proofImage').onclick=()=>modal('Sheet preview','<img style="max-width:100%" src="'+proofURL(job,e)+'" alt="Prepared sheet">',[['Back to details',()=>proof(job,index,history),true]],true);
 if(job.pages.length>1){
  $('backPage').disabled=index===0;$('nextPage').disabled=index===job.pages.length-1;
  $('backPage').onclick=()=>proof(job,index-1,history);$('nextPage').onclick=()=>proof(job,index+1,history)
 }
}
function busy(sending){
 modal(sending?'Sending to Epson L8180':'Preparing print',
 '<div class="busy"><div class="spinner"></div><b id="message">'+(sending?'Sending reviewed sheets…':'Checking artwork and margins…')+'</b></div><progress id="progress"></progress><p>'+
 (sending?'Keep the app open. To cancel, use the printer screen.':'Nothing will print until you approve the rendered sheets.')+'</p>',
 sending?[]:[['Cancel preparation',async()=>{task++;clearTimeout(timeout);await request('cancel',{});close()}]],false,true)
}
async function follow(state,id){
 if(id!==task)return;
 if(state.stage==='error')return errorBox(state.message);
 if(state.stage==='review')return proof(state.job);
 if(state.stage==='sent')return modal('Sent to printer','<div class="status">'+icon('check')+state.job.sent+(state.job.sent===1?' sheet':' sheets')+' transmitted to Epson L8180</div><p>Inspect the printed output. Use the printer screen to cancel a running job.</p>',[['Done',close,true]]);
 if(state.stage==='idle')return close();
 if(state.stage==='preparing'){
  text('message',state.done?state.done+(state.done===1?' page audited…':' pages audited…'):state.message);
  if(state.done){$('progress').max=Math.max(filtered().length,state.done);$('progress').value=state.done}
 }
 timeout=setTimeout(async()=>{
  try{await follow(await request('state'),id)}catch(e){errorBox('Connection interrupted. Check the printer and History before retrying.')}
 },600)
}
async function prepare(chart){
 if(!chart&&!filtered().length)return errorBox('Choose valid page numbers in this PDF. Check the odd or even page filter.');
 if(!$('controls').checkValidity()){close();$('controls').reportValidity();return}
 const id=++task;busy(false);
 try{await follow(await request('prepare',{document:doc?.id,settings:settings(chart)}),id)}
 catch(e){errorBox(e.message)}
}
async function send(job){
 const id=++task;busy(true);
 try{await follow(await request('send',{confirm:job.id}),id)}
 catch(e){errorBox(e.message+' Check the printer before retrying.')}
}
$('review').onclick=()=>prepare();
request('start').then(data=>{
 printerHost=data.host;printerPort=data.port||9100;
 openDocument(data.document,data.document?.count>=4?4:1);
 if(['sending','preparing','review'].includes(data.state.stage)){busy(data.state.stage==='sending');follow(data.state,++task)}
}).catch(e=>errorBox(e.message))
function applyPreset(settings){
 advanced={...defaults};
 for(const key of Object.keys(advanced)){
  if(key in settings)advanced[key]=settings[key]
 }
 quality=settings.quality;
 for(const name of ['paper','media','feeder'])$(name).value=settings[name];
 const custom=settings.paper.match(/^([\d.]+)x([\d.]+)mm$/);
 if(custom){$('paper').value='custom';$('width').value=custom[1];$('height').value=custom[2]}
 $('borders').value=settings.borderless?'borderless':settings['white-margins']?'white':settings.borderless===false?'standard':'auto';
 $('ink').value=Math.round(settings.ink*100);
 update();loadPreview();close();toast('Preset applied. Check the selected pages and copies.')
}
async function presets(){
 try{
  const records=Object.entries(await request('presets'));
  modal('Print presets','<p>Save the current paper, quality, ink and advanced settings on this Mac. Pages and copies stay with the current job.</p>'+
   '<label>New preset name<input id="presetName" maxlength="60" placeholder="e.g. Matte A4 · Rear feeder"></label>'+
   (records.length?'<h3>Saved presets</h3>':'')+
   records.map(([name,s],i)=>'<div class="row"><button class="presetName" id="load'+i+'"><span><b>'+esc(name)+'</b>'+esc(s.paper+' · '+s.media+' · '+s.quality+' · '+feederLabels[s.feeder])+'</span></button><button id="remove'+i+'" title="Remove preset">'+icon('x')+'</button></div>').join(''),
   [['Cancel',close],['Save current settings',async()=>{
    const name=value('presetName').trim();
    if(!name||records.some(([k])=>k===name)){$('presetName').setCustomValidity('Choose a unique preset name.');$('presetName').reportValidity();return}
    const s=settings();
    for(const key of ['pages','collate','reverse','subset','copies'])delete s[key];
    await request('preset',{name,settings:s});close();toast('Saved '+name)
   },true]]);
  $('presetName').oninput=()=>$('presetName').setCustomValidity('');
  records.forEach(([name,s],i)=>{
   $('load'+i).onclick=()=>applyPreset(s);
   $('remove'+i).onclick=()=>modal('Remove preset?','<p>'+esc(name)+'</p>',[['Cancel',presets],['Remove',async()=>{await request('preset',{name});await presets()},true]])
  })
 }catch(e){errorBox(e.message)}
}
$('presets').onclick=presets;

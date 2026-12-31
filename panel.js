"use strict";
const online=location.protocol==='https:';
const $=id=>document.getElementById(id), main=$('main'), modal=$('modal');
let key='', selected='', nodes=[], timer, busy=false, syncing=false, samples=new Map(), mobile=new Map(), notice;
let fa=localStorage.getItem('ravan-language')==='fa';
const tr=(persian,english)=>fa?persian:english;
const e=a=>String(a??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(x,d=1)=>Number.isFinite(x)?x.toFixed(d):'—';
const ms=x=>fmt(x)+' ms', unit=(n,u)=>`<bdi dir="ltr">${e(n)} <small>${u}</small></bdi>`;
const modes=['latency','smart','pulse','game','speed','auto','tcp'];
const textPorts=n=>Object.entries(n.ports).map(([p,v])=>+p===v?p:p+'='+v).join(', ');
const median=a=>{const v=[...a].sort((a,b)=>a-b),i=v.length>>1;return v.length%2?v[i]:(v[i]+v[i-1])/2};
const glyphs={R:['11110','10001','11110','10100','10010','10001'],A:['01110','10001','10001','11111','10001','10001'],V:['10001','10001','10001','10001','01010','00100'],N:['10001','11001','11001','10101','10011','10001']};
[...'RAVAN'].forEach((c,i)=>glyphs[c].forEach((row,y)=>[...row].forEach((v,x)=>{if(v==='1')$('logo').innerHTML+=`<rect x="${i*7+x}" y="${y}" width="1.02" height="1.02"/>`})));
const icons={
phone:'M8 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M11 18h2',
route:'M4 12h4l3-8 4 16 3-8h3',
loss:'M3 7a15 15 0 0 1 18 0M6 11a10 10 0 0 1 12 0M9 15a5 5 0 0 1 6 0M12 19h.01',
users:'M3 20v-2c0-3 2-5 5-5h4c3 0 5 2 5 5v2M10 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M17 4q5 3 0 6M19 14q3 1 3 5',
chart:'M4 20V4M4 20h16M8 15l4-5 3 2 5-7',
box:'M4 3h16v7H4zM4 14h16v7H4zM7 6.5h1M7 17.5h1',
font:'M3 19 9 4l6 15M5 14h8M17 12q5-2 5 2v5M22 15q-6-1-6 2t6 1',
lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
out:'M10 4H4v16h6M10 12h11M17 8l4 4-4 4',
plus:'M12 4v16M4 12h16',chevron:'m8 5 7 7-7 7'};
const icon=k=>`<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="${icons[k]}"/></svg>`;
const weights=['Regular','Bold','ExtraBlack'];
function fontStore(data){
 return new Promise((resolve,reject)=>{
 const req=indexedDB.open('ravan-typography',1);
 req.onupgradeneeded=()=>req.result.createObjectStore('fonts');
 req.onerror=()=>reject(req.error);
 req.onsuccess=()=>{
 const db=req.result,tx=db.transaction('fonts',data?'readwrite':'readonly');
 const f=tx.objectStore('fonts'),op=data?f.put(data,'bakh'):f.get('bakh');
 tx.oncomplete=()=>{db.close();resolve(op.result)};tx.onabort=()=>reject(tx.error)
 }})
}
let loadedFaces=[];
async function applyFonts(buffers){
 if(!buffers?.length)return;
 const faces=await Promise.all(buffers.map((bin,i)=>new FontFace('RavanLocal',bin,{weight:String([400,700,900][i])}).load()));
 for(const face of loadedFaces)document.fonts.delete(face);
 for(const face of faces)document.fonts.add(face);
 loadedFaces=faces;
 document.documentElement.classList.add('bakh');
 $('font').classList.add('mint')
}
fontStore().then(applyFonts).catch(()=>{});
function fontDialog(){
 dialog(tr('تایپوگرافی پنل','Panel typography'),`<h1 class="sample">${tr('راوان، در یک نگاه','Ravan at a glance')}</h1>
 <p>${tr('هر سه فایل یکان‌بخ را با هم انتخاب کنید. فونت‌ها فقط در همین مرورگر ذخیره می‌شوند و به سرور ارسال نمی‌شوند.','Select all three Yekan Bakh WOFF2 files. They stay in this browser and are never sent to a server.')}</p>
 <p class="path" dir="ltr">${weights.map(w=>'YekanBakh-'+w+'.woff2').join('<br>')}</p>
 <label>${tr('انتخاب فایل‌ها','Select fonts')}<input type="file" multiple id="fonts" accept=".woff2"></label>
 <button id="reset" class="danger">${tr('حذف فونت‌های محلی','Clear local fonts')}</button>`);
 $('fonts').onchange=async ev=>{
 try{
 const files=[...ev.target.files],ordered=weights.map(w=>files.find(f=>f.name.toLowerCase()==='yekanbakh-'+w.toLowerCase()+'.woff2'));
 if(ordered.some(f=>!f||f.size>2000000))throw Error();
 const bytes=await Promise.all(ordered.map(f=>f.arrayBuffer()));
 await applyFonts(bytes);await fontStore(bytes);modal.close();flash(tr('یکان‌بخ فعال شد','Yekan Bakh enabled'))
 }catch{if($('err'))$('err').textContent=tr('سه فایل را بررسی کنید و دسترسی حافظهٔ مرورگر را فعال کنید.','Check all three files and allow local browser storage.')}
 };
 $('reset').onclick=async()=>{await fontStore([]);for(const f of loadedFaces)document.fonts.delete(f);loadedFaces=[];document.documentElement.classList.remove('bakh');$('font').classList.remove('mint');modal.close()}
}
$('font').onclick=fontDialog;

function curve(points){
 if(!points.length)return '';
 return points.slice(1).reduce((p,[x,y],i)=>{const [x0,y0]=points[i],m=(x+x0)/2;return p+' C'+m+' '+y0+' '+m+' '+y+' '+x+' '+y},'M'+points[0].join(' '))
}
function spark(arr,i){
 const values=arr.slice(-24).map(s=>[s.client_rtt,s.trunk_ms?.[0]??s.tls?.p50_ms,s.udp?.loss_pct,s.source_ips][i]).filter(Number.isFinite);
 if(values.length<3)return '';
 const lo=Math.min(...values),diff=Math.max(.01,Math.max(...values)-lo);
 const d=curve(values.map((v,j)=>[90*j/(values.length-1),24-(v-lo)*20/diff]));
 return `<svg class="spark" viewBox="0 0 90 32" aria-hidden="true"><path d="${d} L90 32H0Z" fill="currentColor" opacity=".09"/><path d="${d}" stroke="currentColor" stroke-width="1.8" fill="none"/></svg>`
}
function flash(msg){clearTimeout(notice);$('toast').textContent=msg;$('toast').hidden=false;notice=setTimeout(()=>$('toast').hidden=true,5000)}
function header(){
 document.documentElement.lang=fa?'fa':'en';document.documentElement.dir=fa?'rtl':'ltr';
 document.title=tr('راوان · پنل تونل','Ravan · Tunnel console');
 $('lang').textContent=fa?'English':'فارسی';$('font').hidden=!fa;
 $('font').title='یکان‌بخ';$('font').textContent='فونت';
 $('nav').innerHTML=key?[['main','grid',tr('نمای کلی','Overview')],['table','box',tr('تونل‌ها','Tunnels')],['measurement','phone',tr('تست موبایل','Phone test')]].map(([id,k,title])=>'<a href="#'+id+'">'+icon(k)+title+'</a>').join(''):'';
 $('exit').setAttribute('aria-label',tr('خروج','Sign out'));$('exit').textContent=tr('خروج','Sign out');$('exit').hidden=!key;
 $('exit').innerHTML=icon('out')+'<span>'+$('exit').textContent+'</span>';
 $('live').textContent=key?(online?tr('پایش زنده','HTTPS · LIVE'):tr('پایش زنده','LOCAL · LIVE')):online?tr('عمومی · HTTPS','PUBLIC · HTTPS'):tr('اتصال محلی','SSH · LOCAL');
}
function login(){
 clearInterval(timer);key='';nodes=[];selected='';samples.clear();mobile.clear();modal.close();modal.replaceChildren();header();
 main.innerHTML=`<form id="login" class="card login"><span class="tag">${online?tr('راوان / پنل عمومی','RAVAN / PUBLIC CONSOLE'):tr('راوان / پنل خصوصی','RAVAN / PRIVATE CONSOLE')}</span>
 <h1>${tr('ورود به پنل راوان','Access Ravan')}</h1>
 <p class="hint">${online?tr('کلید مدیریت همین سرور را وارد کنید. برای دیدن کلید، دستور زیر را روی سرور اجرا کنید.','Enter the admin key for this server. Run this command on the server to view it.'):tr('در ترمینال سرور، دستور زیر را اجرا کنید. کلید موقت را وارد کنید و اتصال SSH را باز نگه دارید.','Run this on the server. Enter the temporary key and keep the forwarded SSH session open.')}</p>
 <div class="path" dir="ltr"><code><span class="mint">$</span> sudo ravan ${online?'public show':'panel'}</code></div>
 <label>${online?tr('کلید مدیریت','Admin key'):tr('کلید موقت پنل','Temporary console key')}<input id="secret" required type="password" autocomplete="off" maxlength="128"></label>
 <button class="primary">${tr('ورود به پنل','Open console')}</button></form>`;
 $('login').onsubmit=async ev=>{ev.preventDefault();key=$('secret').value.trim();$('secret').value='';try{const data=await api({action:'list'});nodes=data.nodes;dashboard();
 timer=setInterval(refresh,2000)}catch(x){login();flash(x.message)}};
}
async function api(body){
 const res=await fetch('api',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+key},body:JSON.stringify(body),cache:'no-store'});
 if(!res.ok){
   if(res.status===401){login();throw Error(tr('کلید نامعتبر است','Invalid key'))}
   throw Error(res.status===429?tr('یک دقیقه صبر کنید','Wait one minute'):res.status===409?tr('سرویس اجرا نشد. وضعیت پورت و لاگ سرور را بررسی کنید.','Service error. Check port availability and server logs.'):tr('ورودی یا پورت‌ها را بررسی کنید. نام باید انگلیسی و یکتا باشد.','Check input, mapping, unique name and reserved ports.'))
 }
 return res.json()
}
function dashboard(){
 header();
 main.innerHTML=`<div class="row title"><div><h1>${tr('مرکز کنترل راوان','Tunnel overview')}</h1><div class="hint">${tr('پایش کیفیت مسیر و مدیریت اتصال‌های معکوس','Monitor network performance and manage reverse tunnels.')}</div></div><div class="tools"><select id="pick" dir="ltr" aria-label="${tr('تونل','Tunnel')}"></select><button class="primary" id="add">${icon('plus')} ${tr('ساخت تونل','New tunnel')}</button></div></div>
 <section id="details"></section><section id="table" class="card"></section>
 <section id="measurement" class="card"><div class="row"><h2>${icon("phone")}${tr('تأخیر واقعی در v2rayNG','v2rayNG · Real delay')}</h2><span class="tag">${tr('روی گوشی','ON DEVICE')}</span></div>
 <p class="hint">${tr('با همان آدرس تست و اینترنت ثابت، پنج بار Real Delay بگیرید. نتیجه‌ها را به میلی‌ثانیه وارد کنید. این داده‌ها فقط در همین صفحه می‌مانند.','Run Real Delay five times using the same URL and network. Enter results in ms. These values stay in this page only.')}</p>
 <form class="check" id="measure"><input id="results" placeholder="198, 201, 194, 216, 193" aria-label="v2rayNG ms" required maxlength="120"><button>${tr('محاسبه و مقایسه','Compare runs')}</button></form><div id="history"></div></section>`;
 $('pick').onchange=ev=>{selected=ev.target.value;render()};
 $('add').onclick=()=>editor();
 $('measure').onsubmit=ev=>{ev.preventDefault();let a=$('results').value.replace(/[۰-۹]/g,d=>d.charCodeAt(0)-1776).trim().split(/[\s,،]+/).map(Number);
 if(a.length<5||!a.every(v=>v>0&&v<60000))return flash(tr('حداقل پنج عدد مثبت وارد کنید','Enter at least five positive numbers'));
 const n=nodes.find(x=>x.name===selected);if(!n)return;
 const history=mobile.get(selected)||[];history.unshift({mode:n.mode,med:median(a),n:a.length,p95:[...a].sort((x,y)=>x-y)[Math.ceil(a.length*.95)-1]});mobile.set(selected,history.slice(0,6));$('results').value='';historyView()};
 render()
}
function historyView(){
 const h=mobile.get(selected)||[];
 $('history').innerHTML=h.length?`<dl>${h.map((x,i)=>`<div><dt>${e(x.mode)} · n=${x.n}</dt><dd class="number ${h[i+1]&&x.med<h[i+1].med?'mint':''}">${ms(x.med)} ${i===0&&h[1]?' ('+(x.med>h[1].med?'+':'')+ms(x.med-h[1].med)+')':''} · p95 ${ms(x.p95)}</dd></div>`).join('')}</dl><small>${tr('میانهٔ هر نوبت و تغییر نسبت به نوبت قبلی','Median per run and change from the previous run')}</small>`:''
}
function graph(arr){
 if(arr.length<2)return `<p class="hint">${tr('در انتظار دو نمونهٔ تازه…','Waiting for two live samples…')}</p>`;
 const peak=Math.max(.1,...arr.flatMap(x=>[x.down_mbps,x.up_mbps])), y=v=>160-v/peak*145;
 const path=k=>curve(arr.map((p,i)=>[i*590/(arr.length-1),y(p[k])]));
 return `<svg class="chart" viewBox="0 0 600 170" preserveAspectRatio="none" role="img" aria-label="Mbps"><defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#49e0b4" stop-opacity=".22"/><stop offset="1" stop-color="#49e0b4" stop-opacity="0"/></linearGradient></defs>
 ${[15,51,87,123,160].map(v=>`<path d="M0 ${v} H590" stroke="#2b394b" stroke-dasharray="3 4"/>`).join('')}
 <path d="${path('down_mbps')} L590 160 H0Z" fill="url(#fade)"/>
 <path d="${path('down_mbps')}" fill="none" stroke="#49e0b4" stroke-width="2.2"/>
 <path d="${path('up_mbps')}" fill="none" stroke="#76baff" stroke-width="2.2"/></svg>
 <div class="legend"><span>${Math.round(arr.at(-1).ts-arr[0].ts)}s</span><span>0 – ${fmt(peak,2)} Mbps</span><span>${tr('اکنون','Now')}</span></div>`
}
function analyzer(n){
 const s=n.stats,r=s.response_ms||{}, q=s.queue_ms||{}, t=s.trunk_ms||[], c=s.counters||{};
 const entry=n.role==='iran', low=n.mode==='latency';
 const tiles=[
 [entry?tr('اولین پاسخ در ورودی','Entry first response'):tr('اولین پاسخ اینباند','Inbound first response'),r.n?ms(r.p50):'—',r.n?'p95 '+ms(r.p95)+' · n='+r.n:tr('منتظر اتصال تازه','Waiting for new TCP traffic')],
 [tr('اتصال‌های TLS','TLS connections'),t.length?fmt(t[0])+' – '+ms(t.at(-1)):'—',t.length?tr('کمترین تا بیشترین RTT','Fastest to slowest RTT'):tr('نیاز به پروفایل چنداتصالی','Multiplexed profiles only')]];
 if(low){
 tiles.push([tr('انتظار در صف ارسال','Send queue wait'),q.n?ms(q.p95):'—','p95 · '+fmt(s.queued_bytes/1024)+' KiB '+tr('در صف','queued')],
 [tr('پیام‌های در اولویت','Priority frames'),fmt(s.ts?c.priority_frames||0:null,0),fmt(s.ts?(c.alt_early||0)+(c.pulse_early||0):null,0)+' '+tr('تحویل زودتر','early deliveries')]);
 if(entry)tiles.push([tr('انتخاب اتصال سریع‌تر','Slower links avoided'),s.ts?fmt(c.avoided_slow||0,0)+' / '+fmt(c.assigned||0,0):'—',tr('اختلاف امتیاز بیش از ۱۰','Score gap over 10')])
 }
 const note=entry?tr('از اولین دادهٔ کاربر روی سرور داخل تا اولین بایت برگشتی. زمان گوشی را در تست موبایل مقایسه کنید.','Entry measures the first request bytes to the first reply at this server. Compare phone measurements separately.'):tr('از ارسال داده به اینباند تا اولین بایت پاسخ آن. برای تأخیر کاربر، پنل داخل را ببینید.','Inbound time runs from local delivery to the first reply. Client RTT is available on the Iran entry.');
 return `<section class="card analyzer"><div class="row"><h2>${icon("route")}${tr('تحلیل تأخیر','Latency analyzer')}</h2><span class="tag">${tr('۶۰ ثانیهٔ اخیر · زمان‌ها','TIMINGS · LAST 60 S')}</span></div><div class="breakdown">${tiles.map(([label,value,extra])=>`<div><small>${e(label)}</small><strong class="number">${e(value)}</strong><span class="hint">${e(extra)}</span></div>`).join('')}</div><div class="hint">${note}</div></section>`
}
function render(){
 if(!$('pick'))return;
 const n=nodes.find(x=>x.name===selected)||nodes[0];selected=n?.name||'';
 if(!$('results').dataset.forNode||$('results').dataset.forNode!==selected){$('results').value='';$('results').dataset.forNode=selected}
 const opts=nodes.map(x=>`<option>${e(x.name)}</option>`).join('');
 if($('pick').innerHTML!==opts)$('pick').innerHTML=opts;
 $('pick').hidden=$('measurement').hidden=!n;$('pick').value=selected;
 $('table').innerHTML=`<div class="row"><h2>${icon("box")}${tr('مدیریت تونل‌ها','Manage tunnels')}</h2><span class="number dim">${nodes.length} / 24</span></div>`+
 nodes.map(x=>`<div class="row node ${x.name===selected?'selected':''}"><div><div class="row"><code>${e(x.name)}</code><span class="chip ${x.stats.ts?'':'dim'}">${x.stats.ts?tr('فعال','RUNNING'):tr('بدون داده','NO DATA')}</span></div>
 <small class="mapping" dir="ltr">${e(x.role)} · ${e(x.mode)} · :${x.tunnel} · ${e(textPorts(x))}</small></div>
 <div class="tools">${[['select',tr('نمایش','View')],['edit',tr('ویرایش','Edit')],...(x.role==='iran'?[['pairing',tr('لینک','Link')]]:[]),[x.stats.ts?'stop':'start',x.stats.ts?tr('توقف','Stop'):tr('شروع','Start')],['restart',tr('ری‌استارت','Restart')],['remove',tr('حذف','Remove')]].map(([a,label])=>`<button data-name="${e(x.name)}" data-op="${a}" class="${a==='remove'?'danger':''}">${label}</button>`).join('')}</div></div>`).join('');
 if(!n){$('details').innerHTML='';$('table').innerHTML+=`<p class="hint">${tr('برای شروع، تونل داخل را بسازید و لینک خصوصی آن را روی خارج وارد کنید.','Start by creating an Iran entry, then import its private link on Kharej.')}</p>`;return}
 const s=n.stats, u=s.udp||{}, t=s.tls||{}, r=s.trunk_ms||[], a=samples.get(n.name)||[], down=s.down_mbps, up=s.up_mbps;
 if(Number.isFinite(s.ts)&&Number.isFinite(down)&&Number.isFinite(up)&&a.at(-1)?.ts!==s.ts){
 if(a.at(-1)?.since!==s.since)a.length=0;
 a.push(s);if(a.length>60)a.shift();samples.set(n.name,a)}
 const cards=[
 [tr('کاربر تا داخل','Client RTT'),fmt(s.client_rtt),'ms',n.role==='iran'?tr('میانهٔ TCP در ۳۰ ثانیه','30s TCP median · entry'):tr('قابل مشاهده روی داخل','View on Iran entry')],
 [tr('تأخیر تونل','Tunnel RTT'),fmt(r[0]??t.p50_ms),'ms',r.length?tr('سریع‌ترین اتصال پایدار','Fastest persistent socket'):'TLS p50'],
 [tr('افت UDP','UDP loss'),fmt(u.loss_pct),'%',tr('نوسان','Jitter')+' '+ms(u.jitter_ms)],
 [tr('مبدأهای فعال','Active IPs'),fmt(s.source_ips,0),'',fmt(s.active_tcp,0)+' TCP · '+fmt(s.udp_flows,0)+' UDP']];
 const lines=[[tr('پروفایل مؤثر','Effective policy'),s.policy||n.mode],['UDP p50 / p95',fmt(u.p50_ms)+' / '+ms(u.p95_ms)],['TLS p50 / p95',fmt(t.p50_ms)+' / '+ms(t.p95_ms)],[tr('تحویل زودتر','Early copies'),fmt(s.counters?.pulse_early,0)],[tr('اتصال آماده یا پایدار','Ready or persistent'),fmt(s.trunks??s.warm,0)],[tr('حجم از شروع سرویس','Payload since start'),fmt((s.up+s.down)/1048576,2)+' MiB']];
 $('details').innerHTML=`<div class="stats">${cards.map(([title,v,unitName,help],i)=>`<div class="card"><div class="metrichead"><span class="badge">${icon(["phone","route","loss","users"][i])}</span><small>${title}</small></div><div class="row datum"><div class="value">${unit(v,unitName)}</div>${spark(a,i)}</div><div class="hint" ${help.includes('TCP ·')?'dir="ltr"':''}>${e(help)}</div></div>`).join('')}</div>
 <div class="grid"><section class="card"><div class="row"><h2>${icon("chart")}${tr('ترافیک زنده','Live traffic')}</h2><div class="legend"><b class="mint">↓ ${fmt(down,3)} Mbps</b><b class="blue">↑ ${fmt(up,3)} Mbps</b></div></div>${s.ts?graph(a):`<p class="hint">${tr('دادهٔ تازه‌ای نیست. وضعیت سرویس را بررسی کنید.','No fresh data. Check service status.')}</p>`}</section>
 <section class="card"><div class="row"><h2>${icon("route")}${tr('کیفیت مسیر','Path quality')}</h2><span class="chip ${!s.ts||s.game_path==='offline'?'dim':''}">${e(s.game_path||(s.ts?'TCP':'—'))}</span></div>
 <dl>${lines.map(([k,v])=>`<div><dt>${k}</dt><dd class="number">${e(v)}</dd></div>`).join('')}</dl></section></div>${analyzer(n)}`;
 historyView()
}
function dialog(title,content){
 modal.innerHTML=`<div class="row"><h2>${title}</h2><button id="close" aria-label="${tr('بستن','Close')}">×</button></div>${content}<p class="red" id="err" role="alert"></p>`;
 $('close').onclick=()=>modal.close();if(!modal.open)modal.showModal()
}
function pairing(value){
 dialog(tr('لینک خصوصی سرور خارج','Private Kharej setup link'),`<p class="hint">${tr('این لینک دسترسی اتصال می‌دهد. فقط در پنل سرور خارج واردش کنید.','Keep secret. Paste into your Kharej panel only.')}</p><textarea readonly id="link">${e(value)}</textarea><button id="copy">${tr('کپی لینک','Copy link')}</button>`);
 $('copy').onclick=async()=>{try{await navigator.clipboard.writeText(value);$('copy').textContent=tr('کپی شد','Copied')}catch{$('link').select()}}
}
async function send(body){
 if(busy)return;busy=true;
 try{
 const result=await api(body);
 modal.close();if(result.link)pairing(result.link);
 selected=body.name;await refresh(true)
 }catch(err){if(modal.open)$('err').textContent=err.message;else flash(err.message)}
 finally{busy=false}
}
function editor(n){
 dialog(n?tr('ویرایش تونل','Edit tunnel'):tr('ساخت تونل','New tunnel'),`<form id="edit">
 <div class="two"><label>${tr('نام انگلیسی','Name')}<input id="name" value="${e(n?.name||(!nodes.length?'main':''))}" required pattern="[a-z][a-z0-9\\-]{0,23}" maxlength="24" ${n?'readonly':''}></label>
 <label>${tr('نقش سرور','Role')}<select id="role" ${n?'disabled':''}><option value="iran">${tr('داخل','Iran')}</option><option value="kharej">${tr('خارج','Kharej')}</option></select></label></div>
 <div id="import" hidden><label>${tr('لینک خصوصی داخل','Iran setup link')}<textarea id="token" placeholder="ravan://…" autocomplete="off"></textarea></label><div id="review"></div></div>
 <div id="fields"><label>${tr('آدرس سرور داخل','Iran IPv4 or DNS')}<input id="host" value="${e(n?.host)}" ${n?'readonly':''} placeholder="entry.example.org"></label>
 <div class="two"><label>${tr('پورت تونل','Tunnel port')}<input type="number" min="1" max="65535" id="port" value="${n?.tunnel||24443}"></label>
 <label>${tr('تعداد اتصال','Connections')}<input type="number" min="1" max="64" id="pool" value="${n?.pool||4}"></label></div>
 <label>${tr('پورت‌های عمومی و مقصد','Forwarded ports')}<input id="ports" value="${n?e(textPorts(n)):'443'}"></label>
 <small dir="ltr">443,8443=2096,9000-9002</small>
 <label>${tr('پروفایل','Profile')}<select id="mode">${modes.map(x=>`<option value="${x}">${x.toUpperCase()}</option>`).join('')}</select></label></div>
 <p class="hint">${tr('برای Latency نسخهٔ ۰٫۶ را روی هر دو سرور نصب کنید و با ۴ اتصال شروع کنید.','Latency needs 0.6 on both hosts. Start with four connections.')}</p>
 <p class="hint">${tr('تنظیمات دو سرور باید هماهنگ باشند. تغییرات اتصال‌های جاری را قطع می‌کند. پورت پنل یا SSH را فوروارد نکنید.','Match both nodes. Edits restart this tunnel. Never forward admin or SSH ports.')}</p>
 <button class="primary" id="apply"></button></form>`);
 $('role').value=n?.role||'iran';$('mode').value=n?.mode||'smart';
 let approved=null;
 function update(){const imp=!n&&$('role').value==='kharej';$('import').hidden=!imp;$('fields').hidden=imp;
 $('apply').textContent=imp&&!approved?tr('بررسی لینک','Review link'):n?tr('ذخیره و راه‌اندازی مجدد','Apply and restart'):tr('ساخت و اجرا','Create and start')}
 $('role').onchange=update;$('token').oninput=()=>{approved=null;$('review').textContent='';update()};update();
 $('edit').onsubmit=async ev=>{
 ev.preventDefault();
 const body={action:n?'edit':'create',name:$('name').value.trim(),role:$('role').value,mode:$('mode').value,host:$('host').value.trim(),tunnel:$('port').value,pool:$('pool').value,ports:$('ports').value,link:$('token').value.trim()};
 if(!n&&body.role==='kharej'){
 if(!approved){try{approved=await api({action:'preview',link:body.link});$('review').textContent=approved.host+':'+approved.tunnel+' · '+approved.mode+' · '+textPorts(approved);update()}catch(err){$('err').textContent=err.message}return}
 body.approved=approved}
 if(confirm(tr('پورت‌ها و مقصدهای نمایش‌داده‌شده را تأیید می‌کنید؟','Confirm the listed ports and destinations?')))send(body)
 }
}
main.onclick=ev=>{
 const b=ev.target.closest('[data-op]');if(!b)return;
 const name=b.dataset.name,action=b.dataset.op,n=nodes.find(x=>x.name===name);
 if(action==='select'){selected=name;render();window.scrollTo({top:0,behavior:'smooth'});return}
 if(action==='edit')return editor(n);
 if(action==='remove'){
 const answer=prompt(tr('حذف تنظیمات و کلیدهای این تونل. برای تأیید نام را وارد کنید','Delete the tunnel and keys. Type its name to confirm')+' · '+name);
 if(answer===name)send({name,action,confirm:answer});return}
 if(action==='pairing'||confirm(b.textContent+' · '+name+'?'))send({name,action})
};
async function refresh(force=false){
 if(!key||(!force&&(syncing||busy)))return;
 syncing=true;
 try{const data=await api({action:'list'});if(!key)return;nodes=data.nodes;$('live').textContent=(online?tr('پایش زنده','HTTPS · LIVE'):tr('پایش زنده','LOCAL · LIVE'));$('live').classList.remove('dim');render()}
 catch(err){$('live').textContent=tr('قطع ارتباط','OFFLINE');$('live').classList.add('dim');if(key){nodes=nodes.map(n=>({...n,stats:{}}));render()}}
 finally{syncing=false}
}
$('lang').onclick=()=>{
 const secret=$('secret')?.value, results=$('results')?.value;
 fa=!fa;localStorage.setItem('ravan-language',fa?'fa':'en');
 if(key){dashboard();if(results)$('results').value=results}
 else{login();if(secret)$('secret').value=secret}
};
$('exit').onclick=login;
modal.onclose=()=>{if(!modal.open)modal.replaceChildren()};
login();

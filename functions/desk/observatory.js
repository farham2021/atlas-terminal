/* Preview-only server rendering. No credentials or private data. */
const BASE='https://atlas-observatory-monitor.bunnypitacat7.workers.dev';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export async function onRequestGet(context){
 const response=await context.next();if(!response.headers.get('content-type')?.includes('text/html'))return response;
 let html=await response.text();
 try{const r=await fetch(BASE+'/api/quotes',{signal:AbortSignal.timeout(2500),cache:'no-store'});if(!r.ok)throw Error('HTTP');const q=await r.json();if(q.schema!=='ATLAS_CONTINUOUS_QUOTES_V1'||!Array.isArray(q.rows)||q.rows.length!==24)throw Error('SCHEMA');
 const rows=q.rows.filter(x=>x&&Number.isFinite(x.price)&&x.price>0);const snapshot='<div class="server-snapshot"><strong>نمونه ذخیره‌شده سرور · '+esc(q.generated_at)+'</strong><p>قیمت‌ها با زمان منبع؛ تا تأیید مرورگر صرفاً سابقه‌اند.</p><table><tr><th>نماد</th><th>قیمت / واحد</th><th>زمان منبع</th></tr>'+rows.map(x=>'<tr><td>'+esc(x.symbol)+'</td><td>'+esc(x.price)+' '+esc(x.quote)+(x.price_kind==='ORDER_BOOK_MIDPOINT'?' · میانه خرید/فروش':'')+'</td><td>'+esc(x.source_at)+'</td></tr>').join('')+'</table></div>';
 html=html.replace(/(<div id="continuous-quotes"[^>]*>)[\s\S]*?(<\/div>)/,(_,a,b)=>a+snapshot+b);
 html=html.replace('</head>','<script type="application/json" id="atlas-server-bootstrap">'+JSON.stringify(q).replace(/</g,'\\u003c')+'</script></head>');
 }catch{html=html.replace('دریافت آخرین نمونه سرور…','دریافت نمونه سرور ممکن نشد؛ مرورگر منابع را مستقل بررسی می‌کند.');}
 const headers=new Headers(response.headers);headers.delete('content-length');headers.delete('etag');headers.set('Cache-Control','no-store');return new Response(html,{status:response.status,headers});
}

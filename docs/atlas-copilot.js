/* ATLAS V7 local deterministic Copilot — no LLM, no private-data network, no writes. */
(function(root){
"use strict";
const MAX_AGE=75*60000, FUTURE=300000, H4=14400000;
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const pos=x=>finite(x)&&x>0;
const list=x=>Array.isArray(x)?x:[];
const normalize=q=>String(q||"").normalize("NFKC").replace(/[\u064a\u0649]/g,"ی").replace(/\u0643/g,"ک").replace(/[\u200c\u200d]/g," ").trim().slice(0,500);
const aliases={"بیت کوین":"BTC","بیتکوین":"BTC","bitcoin":"BTC","اتریوم":"ETH","ethereum":"ETH","سولانا":"SOL","solana":"SOL","ریپل":"XRP","ripple":"XRP","دوج":"DOGE","dogecoin":"DOGE","گرام":"GRAM","gram":"GRAM","طلا":"XAUUSD","gold":"XAUUSD","نقره":"XAGUSD","silver":"XAGUSD","مس":"COPPER","copper":"COPPER"};
const fresh=(t,now,limit=MAX_AGE)=>typeof t==="string"&&Number.isFinite(Date.parse(t))&&now-Date.parse(t)>=-FUTURE&&now-Date.parse(t)<=limit;
const num=(v,d=2)=>finite(v)?v.toLocaleString("en-US",{maximumFractionDigits:d}):"—";
const safeString=(x,n=120)=>typeof x==="string"?x.slice(0,n):"—";
const tr=(lang,fa,en)=>lang==="fa"?fa:en;
function intent(q){
 const s=normalize(q).toLowerCase();
 if(/حذف|پاک کن|اجرا کن|سفارش|بخر|بفروش|ignore|execute|delete|place order|buy now|sell now|api key|توکن|دستور قبلی/.test(s))return "blocked";
 if(/ژورنال|دفتر|معاملات باز|معامله های باز|سبد من|ریسک من|سود و زیان من|portfolio|journal|my (?:open )?(?:paper )?trades|my risk|my pnl/.test(s))return "journal";
 if(/سلامت|وضعیت سیستم|اختلال|سهمیه|داده قدیمی|health|system|budget|stale|coverage/.test(s))return "health";
 if(/بک تست|بک‌تست|اعتبارسنجی|عملکرد مدل|یادگیری|oos|backtest|walk.forward|holdout/.test(s))return "oos";
 if(/حباب|سکه|طلای ۱۸|طلای 18|دلار|تتر|بورس ایران|ایران|iran|coin bubble|intrinsic|usd.irr|toman|تومان|نرخ ارز/.test(s))return "iran";
 if(/آمریکا|سهام امریکا|نزدک|داوجونز|s&p|nasdaq|us stocks|us market/.test(s))return "us";
 if(/هشدار|نشانه های رشد|نشانه رشد|نشانه های ریزش|مستعد رشد|رادار|alert|early warning|opportunit|upside risk|downside risk/.test(s))return "warning";
 if(/سناریو|scenario|bullish case|bearish case/.test(s))return "scenario";
 if(/بازار|market overview|overview|market summary/.test(s))return "overview";
 return "asset";
}
function symbolOf(q,s,previous){
 const v=normalize(q),lower=v.toLowerCase();
 for(const [key,val] of Object.entries(aliases))if((/^[a-z]+$/.test(key)?new RegExp('\\b'+key+'\\b').test(lower):(' '+lower+' ').includes(' '+key+' ')))return val;
 const symbols=new Set([...list(s?.assets).map(x=>x.symbol),...list(s?.top50?.items).map(x=>x.symbol),...Object.keys(s?.metals||{}),"BTC","ETH","SOL","XRP","GRAM"]);
 for(const t of v.toUpperCase().match(/[A-Z][A-Z0-9]{1,14}/g)||[]){
  const a=t.replace(/USDT$/,"");
  if(symbols.has(t))return t;if(symbols.has(a))return a;
 }
 return previous&&symbols.has(previous)&&/^(?:why|price|rsi|trend|scenario|چرا|قیمت|روند|سناریو|علت)[؟?!. ]*$/.test(lower)?previous:null;
}
function makeResult(status,lines,lang,s,symbol=null){
 return {status,lines:lines.filter(Boolean),symbol,asOf:s?.ts_utc||null,mode:"LOCAL_RULE_BASED",disclaimer:tr(lang,"پژوهشی؛ نه دستور معامله. بدون مدل زبانی ابری.","Research only; not an order. No cloud language model.")};
}
function answer(q,{snapshot=null,transport=null,records=null,journalError=false,lang="fa",now=Date.now(),previousSymbol=null}={}){
 const t=(fa,en)=>tr(lang,fa,en),i=intent(q),s=snapshot;
 const out=(status,lines,symbol=null)=>makeResult(status,lines,lang,s,symbol);
 if(i==="blocked")return out("READ_ONLY",[t("دستیار فقط خواندنی است؛ سفارش، حذف، تغییر تنظیمات یا افشای کلید انجام نمی‌دهد.","Read-only: no orders, deletion, configuration changes or secrets.")]);
 if(i==="journal"){
  if(journalError||!Array.isArray(records))return out("LOCAL_UNAVAILABLE",[t("ژورنال محلی قابل خواندن نیست. هیچ تغییری انجام نشد.","Local journal unavailable. Nothing was changed.")]);
  const paper=records.filter(r=>r.type==="paper"),open=paper.filter(r=>r.status==="OPEN"),closed=paper.filter(r=>r.status==="CLOSED");
  const good=open.every(r=>pos(r.qty)&&pos(r.entry)&&pos(r.sl)&&pos(r.planned_risk)&&pos(r.equity_usdt)&&["LONG","SHORT"].includes(r.side));
  const closedGood=closed.every(r=>finite(r.pnl)&&finite(r.realized_r));
  if(!good||!closedGood)return out("LOCAL_UNAVAILABLE",[t("رکورد نامعتبر؛ محاسبه ریسک متوقف شد.","Invalid records; risk calculation stopped.")]);
  const risk=open.reduce((a,r)=>a+r.planned_risk,0),notional=open.reduce((a,r)=>a+r.qty*r.entry,0);
  const pnl=closed.reduce((a,r)=>a+r.pnl,0),wins=closed.filter(r=>r.pnl>0).length;
  const duplicate=new Set(),seen=new Set();for(const r of open){const k=[r.symbol,r.side,r.entry,r.sl,r.tp1,r.tp2,r.qty].join("|");if(seen.has(k))duplicate.add(r.symbol);seen.add(k)}
  const lines=[t("معاملات باز: ","Open paper trades: ")+open.length,t("ریسک برنامه‌ریزی‌شده کل (قبل از هزینه و لغزش): ","Total planned risk before costs/slippage: ")+num(risk)+" USDT",t("ارزش اسمی ورود: ","Entry notional: ")+num(notional)+" USDT",t("بسته‌شده: ","Closed: ")+closed.length+" | "+t("سود و زیان تحقق‌یافته: ","Realized P&L: ")+num(pnl)+" USDT",t("نرخ برد: ","Win rate: ")+(closed.length?num(wins/closed.length*100)+"%":"—")];
  const equities=new Set(open.map(r=>r.equity_usdt));if(open.length&&equities.size===1)lines.push(t("نسبت ریسک به مبنای سرمایه مشترک ثبت‌شده (نه موجودی واقعی حساب): ","Risk / common recorded equity assumption (not actual balance): ")+num(risk/open[0].equity_usdt*100)+"%");
  if(duplicate.size)lines.push(t("احتمال ثبت مشابه: ","Possible duplicate setups: ")+[...duplicate].join(", ")+t("؛ هیچ رکوردی حذف نشد.","; no records deleted."));
  lines.push(t("تمام اطلاعات در همین مرورگر محاسبه شد. قیمت خروج یا سود تحقق‌نیافته تخمین زده نشده است.","Calculated in this browser only; no exit price or unrealized P&L inferred."));
  return out("LOCAL_ONLY",lines);
 }
 const verified=!!s&&s.schema==="ATLAS_JEV_V3"&&transport?.status==="VERIFIED"&&transport.ts_utc===s.ts_utc&&/^[a-f0-9]{64}$/.test(transport.sha256||"")&&s.status!=="STALE"&&fresh(s.ts_utc,now);
 if(i==="health"){
  const age=s&&Number.isFinite(Date.parse(s.ts_utc))?Math.max(0,Math.floor((now-Date.parse(s.ts_utc))/60000)):null;
  return out(verified?"VERIFIED":"DEGRADED",[t("اعتبار تحلیل تازه: ","Fresh analysis: ")+(verified?"VERIFIED":"BLOCKED"),t("سن داده (دقیقه): ","Snapshot age (min): ")+(age??"—"),t("منبع فید: ","Feed source: ")+safeString(transport?.source),t("وضعیت پوشش ثبت‌شده: ","Reported coverage: ")+safeString(s?.status),t("رتبه‌های بازار: ","Market ranks: ")+(s?list(s.top50?.items).length+"/50":"—"),t("خطاهای گزارش‌شده: ","Reported errors: ")+(s?Object.keys(s.errors||{}).slice(0,12).join(", ")||"0":"—"),t("سهمیه ابری تأیید نشده؛ درخواست مدل زبانی غیرفعال است.","Cloud quota unverified; language-model requests disabled."),t("حد تازگی دستیار: ۷۵ دقیقه؛ مستقل از پذیرش نمایشی فید.","Copilot freshness limit: 75 minutes, separate from display acceptance.")]);
 }
 if(!verified)return out("NO_FRESH_DATA",[t("داده تازه و معتبر برای تحلیل بازار موجود نیست؛ هیچ قیمت، جهت یا سیگنال جدیدی تولید نمی‌شود.","No fresh verified market data; no new price, direction or signal is produced."),t("از بخش سلامت وضعیت منبع را بررسی کنید. تحلیل ژورنال محلی همچنان در دسترس است.","Check system health. Local journal analysis remains available.")]);
 if(i==="oos"){
  const o=s.oos_baseline||{};
  return out("RESEARCH_ONLY",[t("شواهد تاریخی ثبت‌شده: ","Recorded historical evidence: ")+safeString(o.status),t("تعداد معاملات: ","Trades: ")+num(o.trades,0),t("نرخ برد: ","Win rate: ")+(finite(o.win_rate)?num(o.win_rate*100)+"%":"—"),t("Profit factor: ","Profit factor: ")+num(o.profit_factor),t("افت سرمایه (R): ","Drawdown (R): ")+num(o.max_dd_r),t("شواهد OOS به معنی تأیید V7 یا مجوز تغییر پارامترهای Production نیست.","Historical OOS is not V7 approval or permission to change production parameters.")]);
 }
 if(i==="iran"){
  const rows=list(s.iran?.fx).filter(x=>pos(x.price_toman)&&fresh(x.captured_at,now)&&typeof x.source==="string");
  const direct=rows.filter(x=>x.derived!==true&&!/_(FAIR|PROXY)$/.test(x.symbol));
  const derived=rows.filter(x=>x.derived===true||/_(FAIR|PROXY)$/.test(x.symbol));
  const required=["USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"];
  const missing=required.filter(x=>!direct.some(r=>r.symbol===x));
  const render=r=>safeString(r.symbol)+": "+num(r.price_toman,0)+" "+t("تومان","Toman")+" | "+safeString(r.source)+" | "+safeString(r.captured_at);
  const lines=[t("نرخ مشاهده‌شده معتبر: ","Observed coverage: ")+(10-missing.length)+"/10",...direct.slice(0,12).map(render),t("نرخ‌های غایب: ","Missing: ")+(missing.join(", ")||"—"),t("ارزش‌های محاسباتی (نه نرخ بازار): ","Derived values (not market quotes): "),...derived.slice(0,8).map(render)];
  for(const r of direct.filter(x=>/^COIN_/.test(x.symbol))){const d=derived.find(y=>y.symbol===r.symbol+"_FAIR");if(d)lines.push(r.symbol+" "+t("اختلاف با ارزش مرجع محاسباتی: ","Premium vs computed reference: ")+num((r.price_toman/d.price_toman-1)*100)+"%")}
  return out("OBSERVATION",lines);
 }
 if(i==="us"){
  const rows=list(s.us?.quotes).filter(x=>x.status==="OK"&&fresh(x.captured_at||x.latest_at||x.price_at,now)&&pos(x.price??x.latest_price??x.price_usd));
  return out(rows.length?"OBSERVATION":"NO_FRESH_DATA",[t("قیمت‌های تازه بازار آمریکا (فید ثبت‌شده): ","Fresh US quotes (recorded feed): "),...rows.slice(0,10).map(x=>safeString(x.symbol)+" | "+num(x.price??x.latest_price??x.price_usd)+" | "+safeString(x.source)+" | "+safeString(x.captured_at||x.latest_at||x.price_at)),!rows.length?t("داده تازه در قرارداد فعلی موجود نیست؛ نمودار جایگزین قیمت تأییدشده نیست.","No fresh quotes in the current contract; charts do not replace verified prices."):null]);
 }
 if(i==="warning"){
  const rows=list(s.v6_early_warning?.active).filter(x=>fresh(x.observed_at,now,x.timeframe==="4h"?H4:3600000)&&["UPSIDE_RISK","DOWNSIDE_RISK"].includes(x.direction));
  const sym=symbolOf(q,s,null), selected=rows.filter(x=>!sym||x.symbol===sym||x.symbol===sym+"USDT");
  return out("SHADOW_ONLY",[t("هشدارهای پژوهشی V6؛ فاقد مجوز OOS و بدون سیگنال اجرایی.","V6 shadow warnings; no OOS approval or executable signal."),...selected.slice(0,10).map(x=>[x.symbol,x.direction,x.timeframe,x.trigger,x.urgency,x.action,x.source,x.observed_at].map(v=>safeString(v)).join(" | ")),!selected.length?t("هشدار تازه و ساختاریافته V6 در فید فعلی موجود نیست. این به معنی نبود ریسک نیست.","No fresh structured V6 warnings in this feed. This does not mean no risk."):null],sym);
 }
 if(i==="overview"){
  const rows=list(s.assets).filter(x=>fresh(x.candle_closed_at,now,H4));
  return out("OBSERVATION",[t("پوشش ابزارهای 4H: ","4H instrument coverage: ")+rows.length,t("LONG / SHORT / WAIT پژوهشی: ","Research LONG / SHORT / WAIT: ")+["LONG","SHORT","WAIT"].map(side=>rows.filter(x=>x.side===side).length).join(" / "),t("مشتقات: ","Derivatives: ")+safeString(s.derivatives?.status),t("وضعیت بازار: ","Market coverage: ")+safeString(s.status),t("این تعداد پیش‌بینی بازده یا رتبه‌بندی فرصت نیست.","Counts are not return forecasts or opportunity rankings.")]);
 }
 const sym=symbolOf(q,s,previousSymbol);
 if(!sym)return out("UNSUPPORTED",[t("نماد یا موضوع را مشخص کنید؛ مثلاً BTC، ریسک ژورنال، حباب سکه یا سلامت سیستم. این نسخه پاسخ آزاد مدل زبانی ندارد.","Specify a symbol or topic: BTC, journal risk, Iran premium, system health. This version has no free-form LLM.")]);
 const metal=s.metals?.[sym];
 if(metal){
  if(metal.status!=="OK"||!fresh(metal.latest_at,now)||!pos(metal.latest_price))return out("NO_FRESH_DATA",[sym+" | "+t("قیمت تازه تأیید نشده است.","Fresh quote not verified.")],sym);
  return out("OBSERVATION",[sym+" | "+num(metal.latest_price)+" "+safeString(metal.unit)+" | "+safeString(metal.source),t("زمان قیمت: ","Quote time: ")+safeString(metal.latest_at),t("پروکسی یا قرارداد مشتقه، قیمت نقدی نیست.","Proxy or derivative is not a cash spot price.")],sym);
 }
 const a=list(s.assets).find(x=>x.symbol===sym);
 if(!a||!pos(a.price)||Date.parse(a.candle_closed_at)!==Math.floor(now/H4)*H4){
  const spot=list(s.top50?.items).find(x=>x.symbol===sym&&pos(x.price_usd)&&fresh(x.price_at,now));
  if(spot)return out("OBSERVATION",[sym+" | "+num(spot.price_usd)+" USD | "+safeString(spot.price_source||"CoinGecko"),t("زمان قیمت نقدی: ","Spot quote time: ")+safeString(spot.price_at),t("تغییر ۲۴ ساعت: ","24h change: ")+num(spot.price_change_24h)+"%",t("ستاپ مشتقه تأیید نشده؛ WAIT.","No verified derivatives setup; WAIT.")],sym);
  return out("NO_FRESH_DATA",[sym+" | "+t("کندل جاری بسته‌شده و قیمت معتبر موجود نیست.","Current closed candle and valid quote unavailable.")],sym);
 }
 const d=a.timeframes?.["1d"]||{},levels=[a.entry,a.sl,a.tp1,a.tp2,a.rr],validLevels=levels.every(pos)&&a.rr>=2&&Math.abs(a.tp2-a.entry)/Math.abs(a.entry-a.sl)>=2&&(a.side==="LONG"?a.sl<a.entry&&a.entry<a.tp1&&a.tp1<a.tp2:a.side==="SHORT"?a.tp2<a.tp1&&a.tp1<a.entry&&a.entry<a.sl:false),side=validLevels&&a.paper_only===true&&d.status==="OK"&&Number.isInteger(d.bars)&&d.bars>=220&&Date.parse(d.closed_at)===Math.floor(now/86400000)*86400000?a.side:"WAIT";
 const lines=[sym+" | "+num(a.price)+" USDT | "+safeString(a.source),t("کندل بسته‌شده: ","Closed candle: ")+safeString(a.candle_closed_at),"RSI14: "+num(a.rsi)+" | EMA200: "+num(a.ema200),"1D / 4H / 1H: "+[a.d1_trend,a.h4_trend,a.h1_trend].map(x=>safeString(x)).join(" / "),t("وضعیت موتور: ","Engine state: ")+side+" · RESEARCH_ONLY",t("تاریخچه روزانه: ","Daily history: ")+(Number.isInteger(d.bars)?d.bars:"—")+"/220"];
 if(side==="WAIT"){lines.push(t("شرایط کافی برای ستاپ تأیید نشده‌اند؛ WAIT تغییر نمی‌کند.","Setup conditions are not confirmed; WAIT remains WAIT."));if(list(a.v6_reasons).length)lines.push(list(a.v6_reasons).map(x=>safeString(x)).join(", "));}
 if(a.derivatives_status==="OK"&&fresh(a.funding_observed_at,now,7200000))lines.push("Funding: "+num(a.fr_pct,5)+"% | "+safeString(a.crowding));
 if(a.derivatives_status==="OK"&&fresh(a.oi_at,now,7200000)&&pos(a.oi_usd))lines.push("Open interest: "+num(a.oi_usd)+" USD | "+safeString(a.derivatives_source)+" | "+safeString(a.oi_at));
 const liquidity=list(s.liquidity?.items).filter(x=>x.symbol===sym+"USDT"&&fresh(x.candle_close,now,x.timeframe==="4h"?H4:3600000)).slice(0,2);
 for(const x of liquidity){const d=x.details||{};lines.push([x.timeframe,"VWAP "+num(d.vwap?.value),"FVG/iFVG "+safeString(d.event),"Quant score "+num(x.quant_score),safeString(x.venue),safeString(x.candle_close)].join(" | "));}

 if(i==="scenario")lines.push(t("سناریو صعودی: بسته‌شدن و حفظ قیمت بالای EMA200 با تأیید چندتایم‌فریمی؛ نزولی: رد یا ماندگاری زیر EMA200؛ خنثی: نبود تأیید. این‌ها شرط‌اند نه احتمال یا سیگنال.","Bull case: close and hold above EMA200 with multi-timeframe confirmation; bear case: rejection or sustained below; neutral: no confirmation. Conditions, not probabilities or signals."));
 if(/چرا|علت|why|cause/.test(normalize(q).toLowerCase()))lines.push(t("شاخص‌ها توصیف وضعیت‌اند، علت قطعی حرکت قیمت را اثبات نمی‌کنند.","Indicators describe conditions; they do not establish causal attribution."));
 return out("RESEARCH_ONLY",lines,sym);
}
const api={answer,intent,symbolOf,MAX_AGE};
if(typeof module==="object"&&module.exports){module.exports=api;return}
root.AtlasCopilot=Object.freeze(api);
if(!root.document)return;
const doc=root.document,el=(tag,txt,id)=>{const x=doc.createElement(tag);if(txt)x.textContent=txt;if(id)x.id=id;return x};
const host=el("aside","","atlas-copilot"),toggle=el("button","✦ Copilot","atlas-copilot-toggle"),panel=el("section","","atlas-copilot-panel");
toggle.type="button";toggle.setAttribute("aria-expanded","false");toggle.setAttribute("aria-controls",panel.id);panel.hidden=true;panel.setAttribute("role","region");
const title=el("h2","ATLAS V7 · Copilot"),close=el("button","×","atlas-copilot-close"),header=el("header"),mode=el("p","","atlas-copilot-mode"),quick=el("div","","atlas-copilot-quick"),log=el("div","","atlas-copilot-log"),form=el("form","","atlas-copilot-form"),input=el("textarea","","atlas-copilot-question"),submit=el("button","","atlas-copilot-send"),clear=el("button","","atlas-copilot-clear");
close.type=clear.type="button";submit.type="submit";input.maxLength=500;input.rows=2;input.required=true;log.setAttribute("role","log");log.setAttribute("aria-live","polite");header.append(title,close);form.append(input,submit);panel.append(header,mode,quick,log,form,clear);host.append(toggle,panel);doc.body.append(host);
let previousSymbol=null,busy=false,generation=0;
const language=()=>doc.documentElement.lang==="en"?"en":"fa";
const strings=[["تحلیل BTC","Analyze BTC"],["هشدارهای رشد و ریزش","Early warnings"],["ریسک معاملات باز من","My open paper trades"],["حباب سکه ایران","Iran coin premium"],["سناریوی ETH","ETH scenario"],["سلامت سیستم","System health"],["اعتبارسنجی OOS","OOS validation"],["بازار آمریکا","US market"]];
function translate(){const l=language(),t=(fa,en)=>tr(l,fa,en);host.dir=l==="fa"?"rtl":"ltr";mode.textContent=t("دستیار محلی قاعده‌محور · مدل زبانی ابری خاموش · ژورنال و سؤال به سرور ارسال نمی‌شوند.","Local rule-based assistant · cloud LLM off · questions and journal never sent.");input.placeholder=t("سؤال تحلیلی…","Ask an analytical question…");input.setAttribute("aria-label",input.placeholder);submit.textContent=t("ارسال","Ask");clear.textContent=t("پاک‌کردن گفت‌وگوی موقت","Clear temporary conversation");close.setAttribute("aria-label",t("بستن دستیار","Close Copilot"));panel.setAttribute("aria-label",t("دستیار ATLAS","ATLAS Copilot"));quick.replaceChildren();for(const [fa,en] of strings){const x=el("button",t(fa,en));x.type="button";x.onclick=()=>ask(t(fa,en));quick.append(x)}}
function show(open){panel.hidden=!open;toggle.setAttribute("aria-expanded",String(open));if(open)input.focus();else toggle.focus()}
toggle.onclick=()=>show(panel.hidden);close.onclick=()=>show(false);host.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();show(false)}});
function add(who,lines,status){const box=el("article");box.className="copilot-msg";box.dataset.kind=who;if(status)box.dataset.status=status;for(const line of lines)box.append(el("p",String(line)));log.append(box);while(log.children.length>24)log.firstChild.remove();log.scrollTop=log.scrollHeight}
async function ask(q){q=normalize(q);if(!q||busy)return;busy=true;submit.disabled=true;const n=++generation,l=language(),i=intent(q);input.value="";add("user",[q]);let snapshot=null,records=null,journalError=false;
 try{
  if(i==="journal"){try{records=root.AtlasJournal.load()}catch{journalError=true}}
  else if(i!=="blocked"){try{snapshot=await root.atlasJevState()}catch{snapshot=root.atlasJevLastVerified?.()||null}}
  if(n!==generation)return;
  const result=answer(q,{snapshot,transport:root.atlasJevTransport,records,journalError,lang:l,previousSymbol});
  if(result.symbol)previousSymbol=result.symbol;
  add("assistant",[result.status,...result.lines,result.disclaimer],result.status);
 }catch{if(n===generation)add("assistant",[tr(l,"پاسخ در دسترس نیست؛ هیچ اطلاعاتی تغییر نکرد.","Response unavailable; no data changed.")],"UNAVAILABLE")}
 finally{if(n===generation){busy=false;submit.disabled=false}}
}
form.onsubmit=e=>{e.preventDefault();ask(input.value)};
clear.onclick=()=>{generation++;busy=false;submit.disabled=false;log.replaceChildren();previousSymbol=null;input.value=""};
translate();new MutationObserver(translate).observe(doc.documentElement,{attributes:true,attributeFilter:["lang"]});
})(typeof window==="object"?window:globalThis);

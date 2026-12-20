"""Render verified aggregate research evidence; no raw snapshots or private journals."""
import hashlib,html,json,re
from pathlib import Path

def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def render(root,sha):
 root=Path(root)
 if not re.fullmatch(r'[a-f0-9]{40}',sha):raise ValueError('RELEASE_COMMIT')
 load=lambda p:json.loads((root/p).read_text())
 m=load('ops/v7-acceptance.json');r=load('ops/evidence/jev-canonical-replay-20261220.json');h=load('ops/evidence/jev-history-manifest-20261220.json');p=load('ops/v7-canonical-research-protocol.json')
 if m.get('schema')!='ATLAS_V7_ACCEPTANCE_V1' or m.get('full_mission_approved') is not False or {x.get('phase') for x in m.get('phases',[])}!=set(range(6)):raise ValueError('RELEASE_ACCEPTANCE')
 if r.get('status')!='REPRODUCED_DECISIONS_ONLY' or any(r.get(k) is not False for k in ('full_mission_approved','trade_outcomes_evaluated','independent_unseen_holdout','funding_cash_verified','production_parameters_changed','execution_authorized')):raise ValueError('RELEASE_RESEARCH_SCOPE')
 if hashlib.sha256(canonical(p).encode()).hexdigest()!=r.get('protocol_sha256') or h.get('input_series_sha256')!=r.get('input_series_sha256') or h.get('decision_rows_sha256')!=r.get('decision_rows_sha256'):raise ValueError('RELEASE_RESEARCH_HASH')
 if h.get('input_status')!='COMPLETE_INPUTS_ONLY' or h.get('errors') or len(h.get('series',[]))!=9:raise ValueError('RELEASE_INPUT_COVERAGE')
 for name,value in r.get('implementation_sha256',{}).items():
  path=Path(name)
  if path.is_absolute() or '..' in path.parts or hashlib.sha256((root/path).read_bytes()).hexdigest()!=value:raise ValueError('RELEASE_IMPLEMENTATION_HASH')
 if not r.get('implementation_sha256'):raise ValueError('RELEASE_IMPLEMENTATION_MISSING')
 for value in [r.get('decisions'),r.get('numeric_audit_samples'),r.get('numeric_audit_matches'),*[x.get('closed_bars') for x in h['series']]]:
  if type(value) is not int or value<=0:raise ValueError('RELEASE_COUNT')
 if sum(r.get('state_counts',{}).values())!=r['decisions'] or r['numeric_audit_matches']!=r['numeric_audit_samples'] or len(r.get('numeric_audits',[]))!=r['numeric_audit_samples'] or any(x.get('status')!='PASS' or not x.get('checks') or any(c.get('status') not in ('PASS','EXPECTED_UNAVAILABLE') for c in x['checks'].values()) for x in r['numeric_audits']):raise ValueError('RELEASE_NUMERIC_AUDIT')
 e=lambda s:html.escape(str(s),quote=True)
 url='https://github.com/farham2021/atlas-terminal/blob/'+sha+'/'
 count=sum(len(x.get(k,[])) for x in m['phases'] for k in ('open','data_blocked','access_unverified'))
 names=['ممیزی و خط مبنا','پایداری داده','تحلیل قابل توضیح','عملکرد و یادگیری','ترمینال حرفه‌ای','پذیرش نهایی']
 rows=''.join('<tr><td>'+e(names[x['phase']])+'</td><td>'+('تأییدشده' if x['status']=='VERIFIED' else 'معیارهای باز دارد')+'</td><td>'+e(sum(len(x.get(k,[])) for k in ('open','data_blocked','access_unverified')))+'</td></tr>' for x in m['phases'])
 overview='<article id="atlas-v7-release" class="card"><strong dir="ltr">ATLAS PRO V7</strong><h3>قابلیت‌های تأییدشده، همراه وضعیت تکمیل</h3><p>نسخه ۷ روی همین ترمینال فعال است. تأیید نهایی کل مأموریت هنوز صادر نشده است.</p><details><summary>وضعیت شش فاز · '+e(count)+' معیار باز</summary><div class="v61-table-wrap"><table><thead><tr><th>فاز</th><th>وضعیت</th><th>موارد باز</th></tr></thead><tbody>'+rows+'</tbody></table></div><a href="'+url+'ops/v7-acceptance.json">مشاهده گزارش پذیرش همین نسخه</a></details></article>'
 bars=sum(x['closed_bars'] for x in h['series'])
 metrics=[('کندل بسته در ۹ مجموعه',bars),('تصمیم بازسازی‌شده',r['decisions']),('تطبیق عددی منتخب',str(r['numeric_audit_matches'])+' / '+str(r['numeric_audit_samples']))]
 cards=''.join('<div class="card"><small>'+e(k)+'</small><div class="metric" dir="ltr">'+e(f'{v:,}' if isinstance(v,int) else v)+'</div></div>' for k,v in metrics)
 research='<article id="atlas-v7-research" class="card" data-evidence-plane="BACKTEST_DECISIONS_ONLY"><h3>V7 · شواهد بازپخش تاریخی موتور</h3><p>BTC، ETH و SOL · قراردادهای همان بازار OKX · بازه‌های ۱ساعته، ۴ساعته و روزانه UTC</p><div class="grid">'+cards+'</div><p>بازه بررسی: <time dir="ltr">'+e(r['research_start'])+'</time> تا <time dir="ltr">'+e(r['research_end'])+'</time></p><p class="v61-note">این جدول، معاملات Forward Paper نیست. بازپخش تصمیم‌ها، اجرای معامله، سودآوری یا قبولی OOS مستقل را اثبات نمی‌کند؛ آمار و ژورنال بالا جدا باقی می‌مانند.</p><details><summary>روش، محدودیت‌ها و شواهد</summary><p>توابع موتور بدون تغییر پارامتر اجرا شده‌اند. تطبیق عددی به نمونه‌های منتخب محدود است. تأخیر انتشار تاریخی و مبلغ واقعی Funding تأیید نشده‌اند.</p><p><a href="'+url+'ops/evidence/jev-canonical-replay-20261220.json">گزارش بازپخش و تطبیق عددی</a> · <a href="'+url+'ops/evidence/jev-history-manifest-20261220.json">هش و پوشش ورودی‌ها</a></p><code>'+e(r['decision_rows_sha256'])+'</code></details></article>'
 return overview,research

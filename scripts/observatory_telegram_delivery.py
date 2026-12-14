"""Public observer events to existing ATLAS Telegram destination. No trading actions."""
import datetime as dt, hashlib, json, os, pathlib, subprocess, sys, tempfile, urllib.request
UTC=dt.timezone.utc
BASE='https://atlas-observatory-monitor.bunnypitacat7.workers.dev'
def fresh(value,now,seconds):
    try:
        age=(now-dt.datetime.fromisoformat(value.replace('Z','+00:00'))).total_seconds()
        return 0<=age<=seconds
    except (ValueError,TypeError,AttributeError):return False
def plan(q,seen,now,diagnostic=False):
    out=[]
    if diagnostic and 'diagnostic-v1' not in seen:out.append(('diagnostic-v1','ATLAS Observatory · آزمون اتصال اعلان\nپایش پژوهشی مستقل؛ بدون ارسال سفارش.'))
    if q.get('schema')!='ATLAS_CONTINUOUS_QUOTES_V1' or q.get('execution_authorized') is not False or not fresh(q.get('generated_at'),now,360):return out
    for e in q.get('events',[]):
        if e.get('kind')!='OBSERVED_MOVEMENT_NOT_PREDICTION' or not fresh(e.get('observed_at'),now,900):continue
        key=hashlib.sha256(json.dumps(e,sort_keys=True).encode()).hexdigest()
        if key not in seen:out.append((key,f"ATLAS · حرکت مشاهده‌شده {e.get('symbol')}\n{e.get('change_pct')}٪ · {e.get('venue')}\nزمان: {e.get('observed_at')}\nتغییر رخ‌داده بین دو نمونه؛ پیش‌بینی یا مجوز ورود نیست."))
    return out[:5]
def git(folder,*args,check=True):return subprocess.run(['git','-C',str(folder),*args],check=check,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
def main():
    token=os.environ.get('TELEGRAM_TOKEN');chat=os.environ.get('TELEGRAM_CHAT_ID')
    if not token or not chat:raise SystemExit('TELEGRAM_NOT_CONFIGURED: existing ATLAS destination credentials required')
    folder=pathlib.Path(tempfile.mkdtemp(prefix='atlas-delivery-'));branch='atlas-observatory-delivery'
    git(folder,'init');git(folder,'remote','add','origin',os.environ['GITHUB_SERVER_URL']+'/'+os.environ['GITHUB_REPOSITORY']+'.git')
    # Reuse checkout credential helper without exposing or copying the token.
    source=pathlib.Path(os.environ['GITHUB_WORKSPACE']);headers=git(source,'config','--get-regexp',r'http\..*\.extraheader',check=False).stdout
    for line in headers.splitlines():
        key,_,value=line.partition(' ');git(folder,'config',key,value)
    exists=git(folder,'ls-remote','--heads','origin',branch).stdout.strip()
    if exists:git(folder,'fetch','--depth=1','origin',branch);git(folder,'checkout','-B',branch,'FETCH_HEAD')
    else:git(folder,'checkout','--orphan',branch)
    path=folder/'delivery.json';state=json.loads(path.read_text()) if path.exists() else {'schema':'ATLAS_OBSERVATORY_DELIVERY_V1','records':[]}
    seen={r['id'] for r in state['records']};now=dt.datetime.now(UTC)
    with urllib.request.urlopen(urllib.request.Request(BASE+'/api/quotes',headers={'User-Agent':'ATLAS-Observatory-Delivery/1.0','Accept':'application/json'}),timeout=20) as r:q=json.load(r)
    candidates=plan(q,seen,now,os.environ.get('OBS_DIAGNOSTIC')=='YES')
    def save():
        state['generated_at']=dt.datetime.now(UTC).isoformat();path.write_text(json.dumps(state,separators=(',',':')))
        git(folder,'add','delivery.json')
        if git(folder,'diff','--cached','--quiet',check=False).returncode:
            git(folder,'-c','user.name=ATLAS','-c','user.email=github-actions[bot]@users.noreply.github.com','commit','-m','Record Observatory notification receipt');git(folder,'push','origin',branch)
    for key,text in candidates:
        receipt={'id':key,'status':'CLAIMED_NO_AUTOMATIC_RETRY','at':dt.datetime.now(UTC).isoformat()};state['records'].append(receipt);save()
        try:
            request=urllib.request.Request('https://api.telegram.org/bot'+token+'/sendMessage',data=json.dumps({'chat_id':chat,'text':text,'disable_web_page_preview':True}).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(request,timeout=15) as response:data=json.load(response)
            if data.get('ok') is not True:raise ValueError('API_NOT_ACKNOWLEDGED')
            receipt['status']='API_ACKNOWLEDGED'
        except Exception:receipt['status']='UNCONFIRMED_NO_AUTOMATIC_RETRY'
        save()
    print('OBSERVATORY_DELIVERY',len(candidates),'events; credentials and destination omitted')
if __name__=='__main__':main()

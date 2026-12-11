"""News-only delivery. Durable claims before sending; no retry on ambiguous outcome."""
import datetime as dt, json, os, pathlib, re, subprocess, sys, urllib.request, urllib.error
from urllib.parse import urlsplit
from atlas_news_agent import unpack,SCHEMA,canonical,sha
UTC=dt.timezone.utc
def git(root,*args):subprocess.run(["git","-C",str(root),*args],check=True,stdout=subprocess.DEVNULL)
def checkpoint(root,state):
    (root/"delivery.json").write_text(canonical(state))
    git(root,"add","delivery.json")
    if subprocess.run(["git","-C",str(root),"diff","--cached","--quiet"]).returncode==0:return
    git(root,"-c","user.name=ATLAS","-c","user.email=github-actions[bot]@users.noreply.github.com","commit","-m","Checkpoint news channel claims and receipts")
    git(root,"push","origin","HEAD:refs/heads/atlas-news-feed")
def request(url,data,headers):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k):return None
    try:
        req=urllib.request.Request(url,data=data,headers=headers,method="POST")
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as r:return json.loads(r.read(32768))
    except urllib.error.HTTPError as e:return {"http":e.code}
    except Exception:return {}
def configured(channel):
    if channel=="telegram":
        token=os.getenv("TELEGRAM_TOKEN","").strip();chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
        if not token or not chat or not re.fullmatch(r"\d+:[A-Za-z0-9_-]+",token) or not re.fullmatch(r"-?\d+",chat):return None
        return token,chat
    topic=os.getenv("NTFY_TOPIC","").strip()
    if not topic:
        u=urlsplit(os.getenv("NTFY_URL",""))
        if u.scheme=="https" and u.netloc=="ntfy.sh" and not u.query and not u.fragment:topic=u.path.strip("/")
    if not topic:
        base=os.getenv("SUPABASE_URL","").rstrip("/");key=os.getenv("SUPABASE_SERVICE_ROLE_KEY","")
        if urlsplit(base).scheme=="https" and urlsplit(base).netloc=="onnyytvtfcvlzkagijzz.supabase.co" and key:
            try:
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self,*a,**k):return None
                req=urllib.request.Request(base+"/rest/v1/atlas_news_ntfy_config?id=eq.1&select=topic",headers={"apikey":key,"Authorization":"Bearer "+key})
                with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as res:rows=json.loads(res.read(4096))
                if len(rows)==1:topic=rows[0]["topic"]
            except Exception:pass
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}",topic):return None
    return topic,os.getenv("NTFY_TOKEN","").strip()
def send(channel,cfg,message):
    if channel=="telegram":
        token,chat=cfg
        r=request("https://api.telegram.org/bot"+token+"/sendMessage",canonical({"chat_id":chat,"text":message,"disable_web_page_preview":True}).encode(),{"Content-Type":"application/json"})
        mid=(r.get("result") or {}).get("message_id")
        return ("API_ACKNOWLEDGED",str(mid)) if r.get("ok") is True and type(mid) is int and mid>0 else ("REJECTED" if 400<=r.get("http",0)<500 else "UNCONFIRMED",None)
    topic,token=cfg
    headers={"Title":"ATLAS V6 News","Content-Type":"text/plain; charset=utf-8","Priority":"3"}
    if token:headers["Authorization"]="Bearer "+token
    r=request("https://ntfy.sh/"+topic,message.encode(),headers)
    return ("API_ACKNOWLEDGED",r["id"]) if r.get("event")=="message" and r.get("message")==message and isinstance(r.get("id"),str) and r["id"] else ("REJECTED" if 400<=r.get("http",0)<500 else "UNCONFIRMED",None)
def main():
    root=pathlib.Path(sys.argv[1]);p=unpack((root/"latest.json").read_bytes(),SCHEMA)
    now=dt.datetime.now(UTC);age=(now-dt.datetime.fromisoformat(p["generated_at"])).total_seconds()
    if not 0<=age<=4500 or p["execution_authorized"] is not False:raise SystemExit("NEWS_DELIVERY_STALE")
    path=root/"delivery.json";state=json.loads(path.read_text()) if path.exists() else {"schema":"ATLAS_NEWS_DELIVERY_V1","claims":{},"channels":{}}
    claims=state["claims"]
    warnings=[w for w in p["warnings"] if w["status"]=="RESEARCH_WARNING" and w["execution_authorized"] is False and 0<=(now-dt.datetime.fromisoformat(w["observed_at"])).total_seconds()<=3300][:4]
    diagnostic=os.getenv("NEWS_DIAGNOSTIC")=="YES"
    for channel in ("telegram","ntfy"):
        cfg=configured(channel)
        if not cfg:
            state["channels"][channel]={"status":"NOT_CONFIGURED","checked_at":now.isoformat()};continue
        entries=[("diagnostic-20261211",None)] if diagnostic else [(w["id"],w) for w in warnings]
        if sum(k.startswith(channel+":") and v["at"][:10]==now.date().isoformat() for k,v in claims.items())>=24:entries=[]
        pending=[(channel+":"+i,w) for i,w in entries if channel+":"+i not in claims]
        if not pending:
            state["channels"][channel]={"status":"NO_NEW_WARNINGS","checked_at":now.isoformat(),"last_receipt":state["channels"].get(channel,{}).get("last_receipt")};continue
        for key,w in pending:claims[key]={"at":now.isoformat(),"status":"CLAIMED"}
        checkpoint(root,state)
        if diagnostic:msg="ATLAS V6 News diagnostic — real feed received. NOT a trading signal. Sources: "+str(p["counts"]["NEWS_OK"])+"/25. https://atlas-quant-terminal.pages.dev/desk/"
        else:
            msg="ATLAS V6 news research — not an execution signal\n"+"\n".join(w["symbol"]+" "+w["direction"]+" | "+w["trigger"]+" | score "+str(w["impact_score"])+" | "+w["observed_at"]+" | "+w["sources"][0] for _,w in pending)
        status,receipt=send(channel,cfg,msg)
        for key,w in pending:claims[key].update(status=status,receipt=receipt)
        state["channels"][channel]={"status":status,"checked_at":now.isoformat(),"last_receipt":receipt,"diagnostic_only":diagnostic}
        checkpoint(root,state)
    state["generated_at"]=now.isoformat()
    checkpoint(root,state)
    print("NEWS_DELIVERY_RECEIPT "+canonical(state["channels"]))
if __name__=="__main__":main()

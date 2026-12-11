"""One-shot public service acceptance test. No market signal and no secrets in output."""
import datetime
import json
import os
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from atlas_reliability_policy import desk_url

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def main():
    topic=(os.getenv("NTFY_TOPIC") or "").strip()
    configured=(os.getenv("NTFY_URL") or "").strip()
    if not topic and configured:
        u=urlsplit(configured)
        if u.scheme=="https" and u.netloc=="ntfy.sh" and not u.query and not u.fragment:
            topic=u.path.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",topic):
        raise SystemExit("NTFY_NOT_CONFIGURED: supported ntfy.sh topic missing")
    run=os.getenv("GITHUB_RUN_ID","manual")
    message=f"ATLAS V6 delivery diagnostic — no trade or signal. Run {run}. {desk_url()}"
    headers={"Title":"ATLAS V6 TEST","Content-Type":"text/plain; charset=utf-8","Priority":"2"}
    token=(os.getenv("NTFY_TOKEN") or "").strip()
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request("https://ntfy.sh/"+topic,data=message.encode("utf-8"),headers=headers,method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as res:
            body=json.loads(res.read(16384))
    except Exception as e:
        raise SystemExit("NTFY_DELIVERY_FAILED: "+type(e).__name__) from None
    if body.get("event")!="message" or not isinstance(body.get("id"),str) or not body["id"] or body.get("message")!=message:
        raise SystemExit("NTFY_RESPONSE_UNVERIFIED")
    receipt={"channel":"ntfy","status":"API_ACKNOWLEDGED","event_id":body["id"],"run_id":run,"acknowledged_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"diagnostic_only":True}
    Path("v6-ntfy-receipt.json").write_text(json.dumps(receipt),encoding="utf-8")
    print("NTFY_API_ACKNOWLEDGED",receipt["event_id"])

if __name__=="__main__":
    main()

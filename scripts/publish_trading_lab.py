"""Publish a checksum-verified, read-only mirror of the independent paper experiment.
No new experiment, credentials, simulated orders or historical replay.
"""
import argparse
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.request import Request, urlopen

REPO="https://github.com/farham2021/ATLAS-Trading-Lab.git"
RAW="https://raw.githubusercontent.com/farham2021/ATLAS-Trading-Lab/"
NAME="atlas_trading_lab.json"
SCHEMA="ATLAS_LAB_PUBLIC_V1"

def sha(value):
    return hashlib.sha256(value).hexdigest()

def validate(state,journal,now=None):
    if len(state)>4_000_000 or len(journal)>4_000_000:
        raise ValueError("lab size limit")
    s=json.loads(state)
    unsigned=dict(s)
    claimed=unsigned.pop("sha256")
    raw=json.dumps(unsigned,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if sha(raw)!=claimed or sha(journal)!=s["journal_sha256"]:
        raise ValueError("lab checksum")
    events=[json.loads(line) for line in journal.splitlines()]
    if s["journal_count"]!=len(events) or any(row["id"]!=i for i,row in enumerate(events,1)):
        raise ValueError("lab sequence")
    l=s["limits"]
    if s["schema"]!=1 or s["mode"]!="PAPER" or s["status"] not in ("READY","ACTIVE","HALTED","COMPLETED"):
        raise ValueError("lab identity")
    if (l["capital"],l["trade"],l["book"],l["drawdown"],l["hours"])!=(4000,.015,.045,.1,336) or len(l["symbols"])!=24 or len(set(l["symbols"]))!=24:
        raise ValueError("lab limits")
    if s["status"]!="READY" and (type(s["start"]) is not int or s["end"]-s["start"]!=336*3600 or not s["validation"]["ok"]):
        raise ValueError("lab clock")
    if s.get("observed") and s["observed"]>(now if now is not None else time.time())+300:
        raise ValueError("future observation")
    return s

def download(url):
    with urlopen(Request(url,headers={"Cache-Control":"no-cache","User-Agent":"ATLAS-public-lab-mirror/1"}),timeout=15) as r:
        if r.status!=200:raise ValueError("HTTP "+str(r.status))
        data=r.read(8_000_001)
    if len(data)>8_000_000:raise ValueError("response size")
    return data

def verify_package(raw):
    p=json.loads(raw)
    if p["schema"]!=SCHEMA or p["status"]!="VERIFIED" or not re.fullmatch(r"[a-f0-9]{40}",p["source_commit"]):
        raise ValueError("lab package unavailable")
    return validate(p["state"].encode(),p["journal"].encode())

def publish(site):
    package={"schema":SCHEMA,"status":"UNAVAILABLE","source":"independent paper lab"}
    try:
        # Resolve one immutable commit before retrieving both documents: no mixed revision.
        ref=subprocess.check_output(["git","ls-remote",REPO,"refs/heads/main"],timeout=20,text=True).split()
        if len(ref)!=2 or ref[1]!="refs/heads/main" or not re.fullmatch(r"[a-f0-9]{40}",ref[0]):
            raise ValueError("invalid lab commit")
        raw=download(RAW+ref[0]+"/data/state.json")
        journal=download(RAW+ref[0]+"/data/journal.jsonl")
        s=validate(raw,journal)
        package.update(status="VERIFIED",source_commit=ref[0],state=raw.decode(),journal=journal.decode())
        print("LAB_MIRROR_VERIFIED:",ref[0],s["status"],"observed",s["observed"],"cursor",s["cursor"],"journal",s["journal_count"])
    except Exception as exc:
        package={"schema":SCHEMA,"status":"UNAVAILABLE","source":"independent paper lab","reason":type(exc).__name__}
        print("::warning::LAB_MIRROR_UNAVAILABLE: "+type(exc).__name__)
    content=json.dumps(package,separators=(",",":"),allow_nan=False).encode()
    if package["status"]=="VERIFIED":verify_package(content)
    for folder in (site,site/"desk",site/"docs"):
        (folder/NAME).write_bytes(content)

def verify_live(base):
    rows=[download(base.rstrip("/")+"/"+p) for p in (NAME,"desk/"+NAME,"docs/"+NAME)]
    if not all(x==rows[0] for x in rows):raise ValueError("lab mirror path mismatch")
    p=json.loads(rows[0])
    if p.get("schema")==SCHEMA and p.get("status")=="UNAVAILABLE":
        print("::warning::LAB_MIRROR_LIVE_UNAVAILABLE: publication reachable, source unavailable")
        return
    s=verify_package(rows[0])
    print("LAB_MIRROR_LIVE_VERIFIED:",p["source_commit"],s["status"],"observed",s["observed"])

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--site",type=Path)
    p.add_argument("--verify-live")
    a=p.parse_args()
    if a.site:publish(a.site)
    elif a.verify_live:verify_live(a.verify_live)
    else:p.error("choose --site or --verify-live")

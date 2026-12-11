"""ATLAS cold archive v1: private immutable export, no DELETE/UPDATE on source.
Preserve PostgreSQL JSONB text exactly, verify typed roundtrip and downloaded bytes.
Only two explicit historical market tables; no credentials, user or ledger tables.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

TABLES={"atlas_deep_4h_snapshots":48,"atlas_tse_snapshots":500}
# Independently computed by PostgreSQL management SQL on 2026-12-11 with extra_float_digits=3; 0 float8 bit roundtrip mismatches.
# Do not refresh these digests from a partially archived source.
BASELINE={"atlas_deep_4h_snapshots":{"count":6503,"digest":"79e4c44182dde06abdcc94705bc22d6119722897ac6109f4e30e5fc0f9f091e6","max_id":6509,"min_id":1,"last_at":"2026-11-30T10:40:29.251632+00:00","first_at":"2026-09-06T19:34:20.629824+00:00"},"atlas_tse_snapshots":{"count":83332,"digest":"3e0b417a94b98a2a749ce38cea65a59070ea24dc7c28d1de44ab0fed22d1c20a","max_id":83332,"min_id":1,"last_at":"2026-11-30T09:53:08.986515+00:00","first_at":"2026-09-17T18:16:44.306718+00:00"}}
BUCKET="atlas-cold-history-v1"
MAX_OBJECT=5_000_000
MAX_TOTAL=350_000_000
MAX_RESPONSE=24_000_000
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
class Client:
    def __init__(self):
        self.base=os.environ["SUPABASE_URL"].rstrip("/")
        if self.base!="https://onnyytvtfcvlzkagijzz.supabase.co":raise ValueError("wrong project")
        self.key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
        if not self.key:raise ValueError("missing service credential")
        self.opener=build_opener(NoRedirect())
    def request(self,path,method="GET",data=None,ctype="application/json",auth=True):
        h={"Accept":"application/json","Content-Type":ctype,"Accept-Encoding":"gzip","Cache-Control":"no-cache"}
        if auth:h.update(apikey=self.key,Authorization="Bearer "+self.key)
        if method=="POST" and "/storage/v1/object/" in path:h["x-upsert"]="false"
        try:
            with self.opener.open(Request(self.base+path,data=data,method=method,headers=h),timeout=90) as r:
                b=r.read(MAX_RESPONSE+1)
                if len(b)>MAX_RESPONSE:raise ValueError("response limit")
                if r.headers.get("Content-Encoding","").lower()=="gzip":b=gzip.decompress(b)
                if len(b)>MAX_RESPONSE:raise ValueError("decoded response limit")
                return b
        except HTTPError as e:
            code=""
            try:
                x=json.loads(e.read(4096));candidate=str(x.get("code",""))
                if re.fullmatch(r"[A-Za-z0-9_]{1,32}",candidate):code=candidate
            except Exception:pass
            raise HTTPError(path,e.code,"restricted request failed "+code+" "+path.split("?")[0],None,None) from None
    def rpc(self,name,body):
        return json.loads(self.request("/rest/v1/rpc/"+name,"POST",canonical(body)))
    def inventory(self,table):
        # Never perform an unbounded table aggregate through the REST API.
        # The pinned management-SQL inventory is the reference; full export
        # reconciles every ordered row digest. Final migration independently
        # rechecks the complete source under exclusive lock.
        expected=BASELINE[table]
        first=self.page(table,0,expected["max_id"],1)
        if len(first)!=1 or first[0].get("id")!=expected["min_id"]:raise ValueError("source lower bound changed")
        tail=self.page(table,expected["max_id"]-1,9223372036854775807,2)
        if len(tail)!=1 or tail[0].get("id")!=expected["max_id"]:raise ValueError("source upper bound changed")
        return dict(expected)
    def page(self,table,after,upper,size):
        return self.rpc("atlas_archive_page_v1",{"p_table":table,"p_after":after,"p_upper":upper,"p_limit":size})
    def bucket(self):
        path="/storage/v1/bucket/"+BUCKET
        try:b=json.loads(self.request(path))
        except HTTPError as e:
            if e.code not in (400,404):raise
            self.request("/storage/v1/bucket","POST",canonical({"id":BUCKET,"name":BUCKET,"public":False,"file_size_limit":MAX_OBJECT,"allowed_mime_types":["application/gzip","application/json"]}))
            b=json.loads(self.request(path))
        if b.get("id")!=BUCKET or b.get("public") is not False:raise ValueError("archive bucket not private")
    def get(self,name):
        return self.request("/storage/v1/object/authenticated/"+BUCKET+"/"+quote(name,safe="/"))
    def put(self,name,raw,ctype):
        if len(raw)>MAX_OBJECT:raise ValueError("archive object too large")
        try:self.request("/storage/v1/object/"+BUCKET+"/"+quote(name,safe="/"),"POST",raw,ctype)
        except HTTPError as e:
            if e.code not in (400,409):raise
            # Existing object is acceptable only if complete byte-for-byte readback agrees.
        stored=self.get(name)
        if stored!=raw:raise ValueError("archive readback mismatch")
        return stored
    def verify_private(self,name):
        try:self.request("/storage/v1/object/public/"+BUCKET+"/"+quote(name,safe="/"),auth=False)
        except HTTPError as e:
            if e.code in (400,401,403,404):return
            raise
        raise ValueError("archive public download unexpectedly succeeded")
def check_page(rows,after,upper):
    parts=[];hashes=[]
    if not isinstance(rows,list):raise ValueError("invalid page")
    for r in rows:
        if type(r.get("id")) is not int or not after<r["id"]<=upper or r.get("roundtrip_ok") is not True:raise ValueError("invalid source row/roundtrip")
        raw=r["row_text"].encode("utf-8")
        if b"\n" in raw or json.loads(raw).get("id")!=r["id"] or sha(raw)!=r["sha256"]:raise ValueError("row integrity")
        after=r["id"];parts.append(raw+b"\n");hashes.append(r["sha256"])
    return b"".join(parts),hashes,after
def verify_chunk(compressed,meta):
    if len(compressed)!=meta["compressed_bytes"] or sha(compressed)!=meta["compressed_sha256"]:raise ValueError("compressed checksum")
    raw=gzip.decompress(compressed)
    if sha(raw)!=meta["raw_sha256"] or len(raw)!=meta["raw_bytes"]:raise ValueError("raw checksum")
    lines=raw.splitlines()
    ids=[json.loads(x)["id"] for x in lines]
    if not ids or ids!=sorted(set(ids)) or len(ids)!=meta["rows"] or ids[0]!=meta["first_id"] or ids[-1]!=meta["last_id"]:raise ValueError("archive row sequence")
    return [sha(x) for x in lines],ids[-1]
def archive(c,table,pilot=False,budget=MAX_TOTAL):
    inv=c.inventory(table)
    if not re.fullmatch(r"[a-f0-9]{64}",inv["digest"]) or not 0<inv["count"]<=150000 or inv["min_id"]<1:raise ValueError("inventory")
    prefix=table+"/"+inv["digest"]+("/pilot" if pilot else "/full")
    if not pilot:
        try:existing=verify_manifest(c,prefix+"/manifest.json")
        except HTTPError as e:
            if e.code not in (400,404):raise
        else:
            if existing.get("inventory")!=inv or existing.get("compressed_bytes",budget+1)>budget:raise ValueError("existing archive baseline or budget")
            c.verify_private(existing["chunks"][0]["object"])
            print("ARCHIVE_REUSED_VERIFIED",table,existing["rows"],flush=True)
            return existing
    manifest={"schema":"ATLAS_COLD_ARCHIVE_V1","table":table,"inventory":inv,"mode":"PILOT" if pilot else "FULL","chunks":[],"rows":0,"compressed_bytes":0}
    after=0;h=hashlib.sha256();last=0;size=3 if pilot else TABLES[table]
    while after<inv["max_id"]:
        try:rows=c.page(table,after,inv["max_id"],size)
        except HTTPError as e:
            if e.code in (500,502,504) and size>3:
                size=max(3,size//2);continue
            raise
        if not rows:break
        raw,hashes,next_id=check_page(rows,after,inv["max_id"])
        blob=gzip.compress(raw,compresslevel=6,mtime=0)
        if len(blob)>MAX_OBJECT:
            if size<=1:raise ValueError("single row exceeds limit")
            size=max(1,size//2);continue
        if manifest["compressed_bytes"]+len(blob)>budget:raise ValueError("archive budget exceeded")
        name=f"{prefix}/{rows[0]['id']:012d}-{next_id:012d}-{sha(raw)[:16]}.jsonl.gz"
        meta={"object":name,"rows":len(rows),"first_id":rows[0]["id"],"last_id":next_id,"raw_bytes":len(raw),"raw_sha256":sha(raw),"compressed_bytes":len(blob),"compressed_sha256":sha(blob)}
        got=c.put(name,blob,"application/gzip")
        readhashes,last_id=verify_chunk(got,meta)
        if readhashes!=hashes or last_id!=next_id or rows[0]["id"]<=last:raise ValueError("readback row digest")
        if not manifest["chunks"]:c.verify_private(name)
        for x in readhashes:h.update(x.encode("ascii"))
        manifest["chunks"].append(meta);manifest["rows"]+=len(rows);manifest["compressed_bytes"]+=len(blob);after=next_id;last=last_id
        if pilot:break
        if len(manifest["chunks"])%20==0:print("ARCHIVE_PROGRESS",table,manifest["rows"],flush=True)
    if c.inventory(table)!=inv:raise ValueError("source bounds changed; do not migrate")
    if not pilot and (manifest["rows"]!=inv["count"] or last!=inv["max_id"] or h.hexdigest()!=inv["digest"]):raise ValueError("inventory reconciliation failed")
    if pilot and manifest["rows"]!=min(3,inv["count"]):raise ValueError("pilot coverage")
    manifest["row_digest"]=h.hexdigest()
    manifest["status"]="PILOT_VERIFIED" if pilot else "FULL_VERIFIED"
    manifest["source_rows_removed"]=0
    manifest["restore_status"]="TYPED_ROUNDTRIP_AND_READBACK_VERIFIED_NOT_INSERTED"
    manifest["manifest_object"]=prefix+"/manifest.json"
    c.put(manifest["manifest_object"],canonical(manifest),"application/json")
    print("ARCHIVE_"+manifest["status"],table,"rows",manifest["rows"],"bytes",manifest["compressed_bytes"],"digest",manifest["row_digest"],flush=True)
    return manifest
def verify_manifest(c,name):
    m=json.loads(c.get(name));h=hashlib.sha256();count=0;last=0
    if m.get("schema")!="ATLAS_COLD_ARCHIVE_V1" or m.get("status")!="FULL_VERIFIED" or m.get("table") not in TABLES or m.get("manifest_object")!=name:raise ValueError("manifest")
    prefix=name.removesuffix("manifest.json")
    for item in m["chunks"]:
        if not item["object"].startswith(prefix) or item["first_id"]<=last:raise ValueError("manifest path/order")
        hashes,last=verify_chunk(c.get(item["object"]),item)
        for x in hashes:h.update(x.encode("ascii"))
        count+=len(hashes)
    if count!=m["rows"] or count!=m["inventory"]["count"] or last!=m["inventory"]["max_id"] or h.hexdigest()!=m["inventory"]["digest"]:raise ValueError("full restore read verification")
    print("ARCHIVE_RESTORE_READ_VERIFIED",m["table"],count,h.hexdigest(),flush=True)
    return m
def self_test():
    raw=b'{"id": 1, "price": 1.234567890123456789}\n'
    rows=[{"id":1,"row_text":raw[:-1].decode(),"sha256":sha(raw[:-1]),"roundtrip_ok":True}]
    body,hashes,last=check_page(rows,0,1)
    assert body==raw and last==1
    z=gzip.compress(body,mtime=0)
    meta={"compressed_bytes":len(z),"compressed_sha256":sha(z),"raw_bytes":len(raw),"raw_sha256":sha(raw),"rows":1,"first_id":1,"last_id":1}
    assert verify_chunk(z,meta)==(hashes,1)
    for broken in [dict(rows[0],roundtrip_ok=False),dict(rows[0],sha256="0"*64)]:
        try:check_page([broken],0,1)
        except ValueError:pass
        else:raise AssertionError("bad row accepted")
    try:verify_chunk(z+b"x",meta)
    except ValueError:pass
    else:raise AssertionError("tampered gzip accepted")
    print("ARCHIVE_SELF_TEST_PASS")
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--pilot",action="store_true");p.add_argument("--full",action="store_true");p.add_argument("--verify");p.add_argument("--report",type=Path);a=p.parse_args()
    if a.self_test:self_test();return
    if sum(map(bool,[a.pilot,a.full,a.verify]))!=1:p.error("choose mode")
    c=Client();c.bucket()
    if a.verify:verify_manifest(c,a.verify);return
    results=[];remaining=MAX_TOTAL
    for t in TABLES:
        m=archive(c,t,pilot=a.pilot,budget=remaining);remaining-=m["compressed_bytes"];results.append(m)
    if a.report:a.report.write_bytes(canonical({"schema":"ATLAS_COLD_ARCHIVE_REPORT_V1","mode":"PILOT" if a.pilot else "FULL","tables":results,"source_rows_removed":0}))
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("ARCHIVE_FAILED",type(e).__name__,str(e)[:180] if isinstance(e,(ValueError,HTTPError)) else "inspect safely",file=sys.stderr);sys.exit(1)

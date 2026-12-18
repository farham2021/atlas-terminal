"""Read-only byte verification for the isolated Pages release/recovery drill."""
import argparse,datetime as dt,hashlib,json,time,urllib.request

BASE='https://upgrade-v6-1-adaptive-quant.atlas-quant-terminal.pages.dev'

def probe(commit,asset_sha256):
    started=time.monotonic()
    def read(path):
        req=urllib.request.Request(BASE+path+'?probe='+str(time.time_ns()),headers={'Cache-Control':'no-cache','User-Agent':'ATLAS isolated release probe/1.0'})
        with urllib.request.urlopen(req,timeout=15) as response:
            if response.status!=200:raise ValueError('PREVIEW_HTTP_STATUS')
            body=response.read(2_000_001)
        if len(body)>2_000_000:raise ValueError('PREVIEW_RESPONSE_TOO_LARGE')
        return body
    observed=read('/release.txt').decode('ascii').strip()
    if observed!=commit:raise ValueError('PREVIEW_RELEASE_NOT_EXPECTED:'+observed)
    digest=hashlib.sha256(read('/desk/atlas-v61.js')).hexdigest()
    if digest!=asset_sha256:raise ValueError('PREVIEW_ASSET_NOT_EXPECTED')
    if b'<html' not in read('/desk/').lower():raise ValueError('PREVIEW_DOCUMENT_NOT_HTML')
    return {'status':'PASS','scope':'ISOLATED_STATIC_PREVIEW_ONLY_NOT_PRODUCTION_OR_JOURNAL_ROLLBACK',
            'observed_at':dt.datetime.now(dt.timezone.utc).isoformat(),'commit':observed,
            'asset_sha256':digest,'probe_seconds':round(time.monotonic()-started,3),'origin':BASE}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--commit',required=True);parser.add_argument('--asset-sha256',required=True)
    args=parser.parse_args();print(json.dumps(probe(args.commit,args.asset_sha256)))

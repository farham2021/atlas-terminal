"""Bounded orchestration of existing read-only publishers. Never publish data here."""
import datetime as dt
import hashlib
import json
import math
import re
import subprocess
import time
import urllib.request
from atlas_feed_recovery import assess

UTC = dt.timezone.utc
MARKET = 'atlas-jev-feed'
NEWS = 'atlas-news-feed'
BROAD = 'atlas-market-shadow'
RADAR = 'atlas-market-radar'
DESK = 'atlas-v61-feed'
WORKFLOWS = {MARKET:'atlas-jev-feed.yml', NEWS:'atlas-news-intelligence.yml',
             BROAD:'atlas-market-shadow.yml', RADAR:'atlas-market-radar.yml', DESK:'atlas-v61.yml'}


def git(*args):
    return subprocess.check_output(['git', *args], timeout=12, stderr=subprocess.DEVNULL)


def pinned_read(branch):
    if branch not in WORKFLOWS:
        raise ValueError('UNKNOWN_FEED')
    name = 'atlas_state.jev.json' if branch == MARKET else 'latest.json'
    try:
        git('fetch','--depth=1','--no-tags','--no-recurse-submodules','origin','refs/heads/'+branch)
    except (OSError,subprocess.SubprocessError):
        sha=None
    else:
        sha = git('rev-parse','--verify','FETCH_HEAD^{commit}').decode('ascii').strip()
        if not re.fullmatch('[a-f0-9]{40}',sha):
            raise ValueError('INVALID_REF')
        path = sha + ':' + name
        if not 0 < int(git('cat-file','-s',path)) <= 16_000_000:
            raise ValueError('INVALID_SIZE')
        data = git('show',path)
        print(branch,'GIT_SNAPSHOT',sha,flush=True)
    if sha is None:
        # Preserve the public fallback for transport errors only. Do not replace a
        # corrupt, stale or missing object at a successfully resolved head.
        url = 'https://raw.githubusercontent.com/farham2021/atlas-terminal/'+branch+'/'+name
        req = urllib.request.Request(url+'?recovery='+str(int(time.time())),
                                     headers={'User-Agent':'ATLAS-Feed-Recovery/2','Cache-Control':'no-cache'})
        with urllib.request.urlopen(req,timeout=10) as response:
            data=response.read(16_000_001)
        print(branch,'PUBLIC_HTTP_FALLBACK',flush=True)
    if not 0 < len(data) <= 16_000_000:
        raise ValueError('INVALID_SIZE')
    return json.loads(data)


def desk_current(envelope,now):
    try:
        raw=envelope['payload']
        if not isinstance(raw,str) or len(raw)>15_000_000 or envelope['schema']!='ATLAS_V61_V1':
            return False
        if hashlib.sha256(raw.encode()).hexdigest()!=envelope['sha256']:
            return False
        p=json.loads(raw)
        at=dt.datetime.fromisoformat(p['generated_at'].replace('Z','+00:00'))
        # A recent output can still contain the previous hour or a missing input.
        market=p['health']['market']
        source=dt.datetime.fromisoformat(market['at'].replace('Z','+00:00'))
        hour=now.astimezone(UTC).replace(minute=0,second=0,microsecond=0)
        # A transport state is true only at the time it was computed. Check the
        # original input clocks again when deciding whether to request a refresh.
        for name,ttl in (('broad',7200),('radar',1200)):
            item=p['health'][name]
            produced=dt.datetime.fromisoformat(item['at'].replace('Z','+00:00'))
            if (item['status']!='VERIFIED' or produced>at
                    or not 0<=(now-produced).total_seconds()<=ttl):
                return False
        rr=p['policy']['rr_min']
        return (market['status']=='VERIFIED' and hour<=source<=at<=now
                and type(rr) in (int,float) and math.isfinite(rr) and rr>=2
                and p['schema']==envelope['schema'] and p['execution_authorized'] is False
                and p['policy']['daily_min_bars']==220
                and p['policy']['production_parameter_changes'] is False
                and p['forward']['kind']=='FORWARD_PAPER' and 0<=(now-at).total_seconds()<=1800)
    except (AttributeError,KeyError,TypeError,ValueError,OverflowError):
        return False


def run_guard(runs,now):
    for run in runs:
        if run['status']!='completed':
            return 'ALREADY_RUNNING'
    for run in runs:
        start=dt.datetime.fromisoformat(run['createdAt'].replace('Z','+00:00'))
        if (now-start).total_seconds()<900:
            return 'COOLDOWN'
    return 'REQUEST'


def request(branch):
    workflow=WORKFLOWS[branch]
    runs=[]
    for ref in (['main','atlas-professional-preview'] if branch==DESK else ['main']):
        cmd=['gh','run','list','--workflow',workflow,'--branch',ref,'--limit','10','--json','status,createdAt']
        runs.extend(json.loads(subprocess.check_output(cmd,timeout=12)))
    action=run_guard(runs,dt.datetime.now(UTC))
    if action=='REQUEST':
        subprocess.run(['gh','workflow','run',workflow,'--ref','main'],check=True,timeout=15)
        action='RECOVERY_REQUESTED_NOT_YET_VERIFIED'
    print(workflow,action,flush=True)
    return action


def prepare_radar_input(read=pinned_read,dispatch=request,clock=lambda:dt.datetime.now(UTC)):
    """Only scheduled radar requests can start this read-only preflight.

    The consumer cannot cure a missing producer by sleeping. Ask the existing
    guarded broad workflow only if its verified clock is past the preventive
    lead time. Keep the single-writer guard, 900s cooldown and consumer checks.
    """
    try:
        value=read(BROAD)
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        print('RADAR_PREFLIGHT_READ_FAILED',flush=True)
        return 'READ_FAILED'
    verdict=assess(value,BROAD,1800,clock())
    print('RADAR_PREFLIGHT',verdict['reason'],verdict['age_seconds'],flush=True)
    if verdict['reason']=='STALE_FEED':
        return dispatch(BROAD)
    return verdict['reason']


def recover(jev_seconds,trigger='',read=pinned_read,dispatch=request,
            clock=lambda:dt.datetime.now(UTC),sleep=time.sleep,waits=(30,45,55,45,30)):
    """A dispatch is only a request. Recheck its actual publication before dependants."""
    limits={MARKET:jev_seconds,NEWS:2700,BROAD:1800,RADAR:600}
    attempted={}
    def check(branch,limit):
        try:
            value=read(branch)
            result=assess(value,branch,limit,clock())
            print(branch,'RECOVERY_FEED',result['reason'],result['age_seconds'],flush=True)
            return result['current'],value
        except (OSError,ValueError,TypeError,subprocess.SubprocessError):
            print(branch,'READ_FAILED',flush=True)
            return False,{}
    status={}
    previous={}
    for delay in (0,*waits):
        if delay:
            sleep(delay)
        for branch,limit in limits.items():
            if branch in previous and assess(previous[branch],branch,limit,clock())['current']:
                body,good=previous[branch],True
            else:
                good,body=check(branch,limit)
                previous[branch]=body
            status[branch]=good
            if branch==BROAD:
                broad_ready=assess(body,BROAD,3600,clock())['current']
            if good or branch in attempted:
                continue
            if branch==RADAR and not broad_ready:
                print('WAIT_FOR_BROAD',flush=True)
                continue
            attempted[branch]=dispatch(branch)
        if status[MARKET] and status[RADAR] and broad_ready:
            # Never recursively dispatch the collector from its own completion.
            if trigger!='ATLAS V6.1 Adaptive Quant Observatory':
                try:
                    envelope=read(DESK)
                except (OSError,ValueError,TypeError,subprocess.SubprocessError):
                    print('DESK_READ_FAILED_NO_BLIND_DISPATCH',flush=True)
                    break
                if not desk_current(envelope,clock()):
                    attempted[DESK]=dispatch(DESK)
                else:
                    print('DESK_CURRENT',flush=True)
            break
        waiting=any(not status[b] and b!=NEWS and a in ('ALREADY_RUNNING','RECOVERY_REQUESTED_NOT_YET_VERIFIED')
                    for b,a in attempted.items())
        if not waiting:
            break
    print('RECOVERY_OBSERVED',json.dumps(status,sort_keys=True),flush=True)
    return status,attempted

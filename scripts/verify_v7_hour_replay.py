"""Reproduce the two 2026-12-28 checks from local immutable Git objects.

Run from the repository root with python -m scripts.verify_v7_hour_replay
in a clone containing both feed branches. Only fixed public objects are read.
No live API, orders, secrets, dispatches, journal writes or external I/O.
"""
import collections
import datetime as dt
import json
from pathlib import Path
import subprocess

from atlas.v61.analytics import stamp, unpack
from atlas.v61.indicator_audit import reproduce
from atlas.v61.jev_reconciliation import anchor, assess_inputs
from atlas.v61.market_refresh import confirm_market, confirm_hour_rollover, observed_derivatives
from atlas.v61.reference_gate import check

OBJECTS = {
    '21f1da90de35dec71f9b2ed8969aae432b6d3cb1':'latest.json',
    '8cf1fd8fe14c1090190e4d29395130a8b7c4158b':'atlas_state.jev.json',
    'a0cb61e1234342e74de51bb11b91a61fe3ed8941':'latest.json',
    '66daa1e52148933ddd233ba658d0379e8684cea0':'atlas_state.jev.json',
}


def load_git(sha):
    return json.loads(subprocess.check_output(['git','show',sha+':'+OBJECTS[sha]],timeout=15))


def require(condition):
    if not condition:
        raise ValueError('REPLAY_DIFFERENCE')


def verify(load=load_git):
    paired=json.loads(Path('ops/evidence/v7-jev-pair-20261228.json').read_text())
    proof=json.loads(Path('ops/evidence/v7-hour-recheck-20261228.json').read_text())
    pairs=paired['pairs']
    require([v[k] for v in pairs for k in ('journal_commit','market_commit')]==list(OBJECTS))
    pins=[]
    for pair in pairs:
        j=load(pair['journal_commit'])
        m=load(pair['market_commit'])
        desk=unpack(j,'ATLAS_V61_V1')
        market=unpack(m,'ATLAS_JEV_V3')
        require(j['sha256']==pair['journal_payload_sha256'] and m['sha256']==pair['market_payload_sha256'])
        pins.append((pair['market_commit'],m))
        frames=[b for b in desk['mtf'] if b['market']=='PERPETUAL' and b['symbol']=='BTC']
        require(len(frames)==1)
        for tf in ('1H','4H','1D'):
            frame=frames[0]['timeframes'][tf]
            audit=frame['indicator_audit']
            reproduce(audit)
            frame['_jev_anchor']=anchor(audit['frozen_evidence']['input']['rows'],frame,tf,stamp(audit['evaluated_at']))
        outcome=assess_inputs(market,frames,stamp(desk['generated_at']))
        require(outcome==pair['comparison'] and outcome['matched']==3)
    start=stamp(desk['health']['market']['last_success_at'])
    old=unpack(pins[0][1],'ATLAS_JEV_V3',start,4500)
    require(old['ts_utc']==desk['health']['market']['at'])
    require(pins[0][0]==desk['transport']['market']['market_recheck']['commit'])
    require(proof['desk_commit']==pairs[-1]['journal_commit'])
    require([proof['initial_sha256'],proof['next_sha256']]==[m['sha256'] for _,m in pins])
    published=stamp('2026-12-28T03:02:33Z')
    require(published==stamp(proof['next_published_at']))
    clock=start
    def sleep(s):
        nonlocal clock
        clock+=dt.timedelta(seconds=s)
    def read(name):
        require(name=='market')
        return pins[int(clock>=published)]
    def view(p,meta):
        decisions=[check(a,p,clock) for a in p['assets']]
        return dict(recheck=meta['market_recheck'], at=clock.isoformat(), source_at=p['ts_utc'],
                    current_hours=sum(bool(d['checks']['current_1h']) for d in decisions),
                    decisions=collections.Counter(d['state'] for d in decisions),
                    derivative_states=collections.Counter(observed_derivatives(p,a['symbol'],'PERPETUAL',clock)['status'] for a in p['assets']))
    args=(old,desk['transport']['market'],start,read,lambda:clock)
    require(view(*confirm_market(*args))==proof['before'])
    require(view(*confirm_hour_rollover(*args,sleep))==proof['after'])
    print('PASS: retrospective clock replay and two frozen BTC numeric comparisons')


if __name__=='__main__':
    verify()

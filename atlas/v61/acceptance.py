"""Mission readiness assessment. Never a trade gate or automatic release approval."""
import datetime as dt
import math
from atlas.v61.analytics import recent,number,positive,FX_REQUIRED,boundary,stamp,TF

def same_metrics(a,b):
    """Allow floating summation roundoff across Python versions only in reporting."""
    if isinstance(a,dict):
        return isinstance(b,dict) and a.keys()==b.keys() and all(same_metrics(v,b[k]) for k,v in a.items())
    if isinstance(a,list):
        return isinstance(b,list) and len(a)==len(b) and all(same_metrics(x,y) for x,y in zip(a,b))
    if type(a) is float:
        return type(b) is float and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-13,abs_tol=1e-13)
    return type(a) is type(b) and a==b

def forward_blockers(snapshot):
    """Replay reported evidence only. No requests, state transitions or model updates."""
    from atlas.v61.analytics import canonical,performance,walk_forward
    from atlas.v61.funding_history import REFERENCE_FIELDS,reproduce
    from atlas.v61.continuity import journal as checked_journal
    from atlas.v61.forward_audit import verify_hourly_closes,verify_reference
    codes=[]
    try:
        journal=checked_journal(snapshot,stamp(snapshot['generated_at']))
        records=journal['records']
        as_of=stamp(journal['generated_at'])
        for record in records:
            verify_reference(record,as_of)
        if not same_metrics(performance(records,journal['initial_capital_usd']),journal['metrics']):
            raise ValueError('FORWARD_METRICS')
        samples=[]
        for r in records:
            if r.get('status')!='CLOSED':continue
            risk=r['qty']*abs(r['entry']-r['initial_sl'])
            if not (positive(risk) and r.get('fills') and positive(r.get('costs'))):
                raise ValueError('FORWARD_RISK_OR_COST')
            samples.append(dict(id=r['id'],decision_at=r['entered_at'],label_end=r['closed_at'],
                                net_r=r['realized_pnl']/risk,cost_r=r['costs']/risk,kind=r['kind']))
        expected=walk_forward(samples,as_of=as_of)
        actual=snapshot.get('learning') or {}
        if canonical(expected)!=canonical({k:actual.get(k) for k in expected}):
            codes.append('WALK_FORWARD_REPLAY_MISMATCH')
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError):
        return ['FORWARD_EVIDENCE_INVALID']
    # Missing pre-decision candles remain pending, even for an offline recomputation.
    try:
        verify_hourly_closes(records,snapshot.get('replay_audit') or {},as_of,stamp(snapshot['generated_at']))
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError):
        codes.append('FORWARD_CLOSE_EVIDENCE_UNVERIFIED')
    # Recent settlement *rates* are reproducible independently of cash accounting.
    # The historical paper model explicitly lacks assessment exposure and mark prices.
    if records:
        bundle=snapshot.get('funding_history') or {}
        try:
            if not (bundle['original_journal_mutated'] is False and bundle['execution_authorized'] is False
                    and stamp(bundle['as_of'])<=as_of
                    and stamp(bundle['as_of'])<=stamp(bundle['generated_at'])<=stamp(snapshot['generated_at'])):
                raise ValueError('FUNDING_BOUNDARY')
            for r in records[-20:]:
                item=bundle['results'][r['id']]
                if item['reference_record']!={k:r.get(k) for k in REFERENCE_FIELDS}:
                    raise ValueError('FUNDING_RECORD')
                reproduce(bundle,r['id'])
        except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError):
            codes.append('FUNDING_RATE_EVIDENCE_INCOMPLETE')
        if ('FUNDING_RATE_EVIDENCE_INCOMPLETE' in codes or len(records)>20 or any(
                number(bundle['results'][r['id']].get('funding_cost_usd')) is None for r in records)):
            codes.append('FUNDING_CASH_UNVERIFIED')
    return codes

def minimums(bars,rr):
    return (type(bars) is int and bars>=220 and type(rr) in (int,float)
            and math.isfinite(rr) and rr>=2)


def check_manifest(manifest,blockers):
    policy=manifest.get('policy')
    if (manifest.get('schema')!='ATLAS_V7_ACCEPTANCE_V1'
            or manifest.get('full_mission_approved') is not False or not isinstance(policy,dict)
            or not minimums(policy.get('minimum_daily_bars'),policy.get('minimum_rr'))
            or policy.get('real_orders') is not False or policy.get('x')!='DEFERRED'
            or policy.get('automatic_production_parameter_changes') is not False
            or policy.get('independent_labs')!='DO_NOT_MUTATE'):
        blockers.append({'code':'ACCEPTANCE_MANIFEST_INVALID','phase':0})
    phases=manifest.get('phases')
    if (not isinstance(phases,list) or len(phases)!=6
            or any(not isinstance(p,dict) or type(p.get('phase')) is not int for p in phases)
            or {p['phase'] for p in phases}!=set(range(6))):
        blockers.append({'code':'INCOMPLETE_PHASE_INVENTORY','phase':0})
        return
    for phase in phases:
        index=phase['phase']
        if phase.get('status')!='VERIFIED':
            blockers.append({'code':'PHASE_NOT_ACCEPTED','phase':index})
        elif not isinstance(phase.get('verified'),list) or not phase['verified']:
            blockers.append({'code':'PHASE_EVIDENCE_MISSING','phase':index})
        for field in ('open','data_blocked','access_unverified'):
            items=phase.get(field,[])
            if not isinstance(items,list):
                blockers.append({'code':'PHASE_INVENTORY_INVALID','phase':index})
                continue
            for item in items:
                blockers.append({'code':field.upper(),'phase':index,'detail':item})


def global_coverage(rows,published,now):
    if not published or not isinstance(rows,list) or len(rows)!=50:
        return False
    ids=set()
    ranks=set()
    for row in rows:
        if not isinstance(row,dict):
            return False
        rank=row.get('global_rank')
        ident=row.get('id')
        price=row.get('price_usd')
        if (type(rank) is not int or not 1<=rank<=50 or rank in ranks
                or not isinstance(ident,str) or not ident.strip() or ident.strip() in ids
                or row.get('price_status')!='OBSERVED' or type(price) not in (int,float) or not positive(price)
                or not all(recent(row.get('price_at'),at,3600) for at in (published,now))):
            return False
        ranks.add(rank)
        ids.add(ident.strip())
    return True


def current_rate(row,published,now):
    price=row.get('price_toman')
    inputs=row.get('inputs_at',[])
    if (not published or row.get('data_class') not in ('OBSERVED','COMPUTED')
            or type(price) not in (int,float) or not positive(price) or not isinstance(inputs,list)):
        return False
    for at in (published,now):
        if not recent(row.get('captured_at'),at,7200):
            return False
        for source in inputs:
            if isinstance(source,str) and len(source)==10:
                try:
                    day=dt.date.fromisoformat(source)
                except ValueError:
                    return False
                if day.isoformat()!=source or not 0<=(at.date()-day).days<=4:
                    return False
            elif not recent(source,at,7200):
                return False
    return True


def check_snapshot(snapshot,now,blockers):
    from atlas.v61.analytics import POLICY
    if snapshot.get('schema')!='ATLAS_V61_V1':
        blockers.append({'code':'SNAPSHOT_SCHEMA_INVALID','phase':0})
    if not recent(snapshot.get('generated_at'),now,1800):
        blockers.append({'code':'SNAPSHOT_NOT_CURRENT','phase':1})
    policy=snapshot.get('policy')
    if (not isinstance(policy,dict) or not minimums(policy.get('daily_min_bars'),policy.get('rr_min'))
            or policy.get('roundtrip_bps')!=POLICY['roundtrip_bps']
            or policy.get('production_parameter_changes') is not False):
        blockers.append({'code':'POLICY_NOT_VERIFIED','phase':1})
    if (snapshot.get('mode')!='RESEARCH_AND_FORWARD_PAPER_ONLY'
            or snapshot.get('execution_authorized') is not False or snapshot.get('x')!='DEFERRED'):
        blockers.append({'code':'OPERATING_CONSTRAINTS','phase':0})
    for key,ttl in {'market':4500,'radar':1200,'broad':7200,'news':7200}.items():
        health=(snapshot.get('health') or {}).get(key) or {}
        if health.get('status')!='VERIFIED' or not recent(health.get('at'),now,ttl):blockers.append({'code':'FEED_NOT_CURRENT','phase':1,'source':key})
    universe=snapshot.get('universe') or {};rows=universe.get('global_top50') or []
    from atlas.v61.eligibility import valid_groups
    if not valid_groups(snapshot.get('category_evidence'),now):blockers.append({'code':'CATEGORY_EVIDENCE_NOT_CURRENT','phase':1})
    published=stamp(snapshot.get('generated_at'))
    if not global_coverage(rows,published,now):
        blockers.append({'code':'GLOBAL_RANK_OR_PRICE_COVERAGE','phase':1})
    fx=snapshot.get('fx') or {};covered={r.get('covers') for r in fx.get('rows',[]) if current_rate(r,published,now)}
    if not set(FX_REQUIRED)<=covered:blockers.append({'code':'EFFECTIVE_FX_INCOMPLETE','phase':1})
    numeric=[];frozen_count=0
    from atlas.v61.indicator_audit import reproduce as reproduce_indicators,FIELDS
    for market_row in snapshot.get('mtf') or []:
        for tf,row in (market_row.get('timeframes') or {}).items():
            audit=row.get('indicator_audit') or {}
            if row.get('status')=='OK' or audit:
                numeric.append(audit)
                valid=tf in TF and stamp(row.get('closed_at'))==boundary(now,tf) and audit.get('source')==row.get('source') and audit.get('instrument')==row.get('instrument') and audit.get('timeframe')==tf and audit.get('status')=='PASS' and isinstance(audit.get('input_sha256'),str) and len(audit['input_sha256'])==64 and audit.get('closed_at')==row.get('closed_at')
                valid=valid and all((audit.get('checks') or {}).get(k,{}).get('status') in ('PASS','EXPECTED_UNAVAILABLE') and (audit.get('checks') or {}).get(k,{}).get('reported')==row.get(k) for k in FIELDS)
                if audit.get('frozen_input_available'):
                    try:
                        reproduce_indicators(audit)
                        valid=valid and all(row.get(k)==v for k,v in audit['frozen_evidence']['reported'].items())
                        frozen_count+=1
                    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):valid=False
                if not valid:blockers.append({'code':'INDICATOR_AUDIT_NOT_VERIFIED','phase':2,'symbol':market_row.get('symbol'),'market':market_row.get('market'),'timeframe':tf})
    if not numeric or frozen_count==0:blockers.append({'code':'REPRODUCIBLE_INDICATOR_INPUT_MISSING','phase':2})
    from atlas.v61.service_observations import analytical_clocks,verify,observe
    from atlas.v61.reference_gate import review_current
    blockers.extend({'code':code,'phase':3} for code in forward_blockers(snapshot))
    try:
        state=verify(snapshot.get('service_observations'))
        if state['latest']!=observe(snapshot,stamp(snapshot.get('generated_at'))):
            raise ValueError('SERVICE_SAMPLE_MISMATCH')
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        blockers.append({'code':'SERVICE_HISTORY_NOT_VERIFIED','phase':0})
    for channel,current in analytical_clocks(snapshot,now).items():
        if not current:blockers.append({'code':'CLOSED_BARS_NOT_CURRENT','phase':1,'source':channel})
    for diagnostic in snapshot.get('diagnostics') or []:
        if diagnostic.get('state')=='REVIEW' and not review_current(diagnostic,snapshot,now):
            blockers.append({'code':'REVIEW_EVIDENCE_INVALID','phase':2,'symbol':diagnostic.get('symbol')})
    source=(snapshot.get('health',{}).get('market') or {}).get('at')
    if not stamp(source) or stamp(source) < boundary(now,'1H'):
        blockers.append({'code':'JEV_PREVIOUS_HOUR','phase':1})
    audit=snapshot.get('jev_reconciliation') or {}
    expected={(b.get('symbol'),tf) for b in snapshot.get('mtf',[])
              if b.get('market')=='PERPETUAL' for tf in ('1H','4H','1D')}
    verified={(r.get('symbol'),r.get('timeframe')) for r in audit.get('rows',[])
              if r.get('timeframe') in ('1H','4H','1D') and r.get('status')=='MATCH'
              and stamp(r.get('closed_at'))==boundary(now,r['timeframe'])
              and r.get('bars')==250 and r.get('failed_fields')==[]}
    if (not expected or expected!=verified or len(audit.get('rows',[]))!=len(expected)
            or audit.get('status')!='MATCH_FOR_SELECTED_FRAMES'
            or not source or source!=audit.get('source_at') or audit.get('execution_authorized') is not False):
        blockers.append({'code':'JEV_SELECTED_FRAMES_NOT_RECONCILED','phase':2})
    learning=snapshot.get('learning') or {}
    if learning.get('status')!='RESEARCH_CANDIDATE' or len(learning.get('folds',[]))<3 or not learning.get('input_sha256'):
        blockers.append({'code':'OOS_EVIDENCE_INSUFFICIENT','phase':3})
    if ((learning.get('independent_holdout') or {}).get('status')!='PASSED'
            or (learning.get('guardrails') or {}).get('independent_holdout_still_required') is not False):
        blockers.append({'code':'INDEPENDENT_HOLDOUT_NOT_PASSED','phase':3})
    if learning.get('production_parameters_changed') is not False: blockers.append({'code':'PARAMETER_MUTATION','phase':3})
    if (snapshot.get('forward') or {}).get('metrics',{}).get('reconciliation')!='PASS':blockers.append({'code':'JOURNAL_NOT_RECONCILED','phase':3})


def assess(snapshot,manifest,now):
    blockers=[]
    manifest=manifest if isinstance(manifest,dict) else {}
    snapshot=snapshot if isinstance(snapshot,dict) else {}
    for check,args,code in ((check_manifest,(manifest,),'ACCEPTANCE_MANIFEST_INVALID'),
                            (check_snapshot,(snapshot,now),'SNAPSHOT_EVIDENCE_INVALID')):
        try:
            check(*args,blockers)
        except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError):
            blockers.append({'code':code,'phase':0})
    return {'schema':'ATLAS_V7_ACCEPTANCE_REPORT_V1','evaluated_at':now.isoformat(),'status':'NOT_ACCEPTED' if blockers else 'READY_FOR_FINAL_REVIEW','full_mission_approved':False,'blockers':blockers,'blocker_count':len(blockers),'phase_inventory_date':manifest.get('audit_date_tehran') if isinstance(manifest,dict) else None,'scope':'Software readiness and supplied evidence only. No profit guarantee, trade authorization or automatic deployment approval.'}

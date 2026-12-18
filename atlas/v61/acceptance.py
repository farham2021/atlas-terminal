"""Mission readiness assessment. Never a trade gate or automatic release approval."""
from atlas.v61.analytics import recent,number,positive,FX_REQUIRED

def assess(snapshot,manifest,now):
    blockers=[]
    phases=manifest.get('phases',[]) if isinstance(manifest,dict) else []
    if {p.get('phase') for p in phases}!=set(range(6)) or len(phases)!=6:
        blockers.append({'code':'INCOMPLETE_PHASE_INVENTORY','phase':0})
    for phase in phases:
        if phase.get('status')!='VERIFIED':blockers.append({'code':'PHASE_NOT_ACCEPTED','phase':phase.get('phase')})
        for field in ('open','data_blocked','access_unverified'):
            for item in phase.get(field,[]):blockers.append({'code':field.upper(),'phase':phase.get('phase'),'detail':item})
    policy=snapshot.get('policy') or {}
    if number(policy.get('daily_min_bars')) is None or number(policy['daily_min_bars'])<220 or number(policy.get('rr_min')) is None or number(policy['rr_min'])<2 or policy.get('production_parameter_changes') is not False:
        blockers.append({'code':'POLICY_NOT_VERIFIED','phase':1})
    if snapshot.get('execution_authorized') is not False or snapshot.get('x')!='DEFERRED':blockers.append({'code':'OPERATING_CONSTRAINTS','phase':0})
    for key,ttl in {'market':4500,'radar':1200,'broad':7200,'news':7200}.items():
        health=(snapshot.get('health') or {}).get(key) or {}
        if health.get('status')!='VERIFIED' or not recent(health.get('at'),now,ttl):blockers.append({'code':'FEED_NOT_CURRENT','phase':1,'source':key})
    universe=snapshot.get('universe') or {};rows=universe.get('global_top50') or []
    from atlas.v61.eligibility import valid_groups
    if not valid_groups(snapshot.get('category_evidence'),now):blockers.append({'code':'CATEGORY_EVIDENCE_NOT_CURRENT','phase':1})
    if len(rows)!=50 or {r.get('global_rank') for r in rows}!=set(range(1,51)) or any(r.get('price_status')!='OBSERVED' or not recent(r.get('price_at'),now,3600) for r in rows):
        blockers.append({'code':'GLOBAL_RANK_OR_PRICE_COVERAGE','phase':1})
    fx=snapshot.get('fx') or {};covered={r.get('covers') for r in fx.get('rows',[]) if r.get('data_class') in ('OBSERVED','COMPUTED') and positive(r.get('price_toman')) and recent(r.get('captured_at'),now,7200)}
    if not set(FX_REQUIRED)<=covered:blockers.append({'code':'EFFECTIVE_FX_INCOMPLETE','phase':1})
    learning=snapshot.get('learning') or {}
    if learning.get('status')!='RESEARCH_CANDIDATE' or len(learning.get('folds',[]))<3 or not learning.get('input_sha256'):
        blockers.append({'code':'OOS_EVIDENCE_INSUFFICIENT','phase':3})
    if (learning.get('independent_holdout') or {}).get('status')!='PASSED':blockers.append({'code':'INDEPENDENT_HOLDOUT_NOT_PASSED','phase':3})
    if learning.get('production_parameters_changed') is not False: blockers.append({'code':'PARAMETER_MUTATION','phase':3})
    if (snapshot.get('forward') or {}).get('metrics',{}).get('reconciliation')!='PASS':blockers.append({'code':'JOURNAL_NOT_RECONCILED','phase':3})
    return {'schema':'ATLAS_V7_ACCEPTANCE_REPORT_V1','evaluated_at':now.isoformat(),'status':'NOT_ACCEPTED' if blockers else 'READY_FOR_FINAL_REVIEW','full_mission_approved':False,'blockers':blockers,'blocker_count':len(blockers),'phase_inventory_date':manifest.get('audit_date_tehran') if isinstance(manifest,dict) else None,'scope':'Software readiness and supplied evidence only. No profit guarantee, trade authorization or automatic deployment approval.'}

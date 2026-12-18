"""Bounded CoinGecko category evidence; never infer asset type from a ticker."""
from atlas.v61.analytics import recent

CATEGORIES=('stablecoins','wrapped-tokens')
TTL=86400
RETRY=3600

def valid_groups(state,now):
    if not isinstance(state,dict):return False
    groups=state.get('groups',{})
    if not isinstance(groups,dict):return False
    return all(isinstance(groups.get(k),dict) and recent(groups[k].get('received_at'),now,TTL)
               and isinstance(groups[k].get('ids'),list) and groups[k]['ids']
               and all(isinstance(x,str) and x for x in groups[k]['ids']) for k in CATEGORIES)

def collect(previous,now,read):
    """At most two category queries per daily refresh; failed refresh backs off 1h.

    A category's first 250 members ordered by market cap cover the ranked top-250
    scope. This is publisher taxonomy, not contract or exchange identity proof.
    Cached membership keeps its original receive clock, including after failure.
    """
    import copy
    state=copy.deepcopy(previous or {})
    if valid_groups(state,now):return {**state,'status':'VERIFIED','cache_used':True}
    if recent(state.get('last_attempt_at'),now,RETRY):return {**state,'status':'UNAVAILABLE','cache_used':False}
    groups=state.get('groups',{});state['last_attempt_at']=now.isoformat()
    for category in CATEGORIES:
        old=groups.get(category,{})
        if recent(old.get('received_at'),now,TTL) and old.get('ids'):continue
        try:
            rows=read({'vs_currency':'usd','category':category,'order':'market_cap_desc','per_page':250,'page':1,'sparkline':'false'})
            if not isinstance(rows,list) or not 1<=len(rows)<=250:raise ValueError('CATEGORY_RESPONSE')
            ids=[r.get('id') for r in rows if isinstance(r,dict)]
            if len(ids)!=len(rows) or any(not isinstance(x,str) or not x for x in ids) or len(set(ids))!=len(ids):raise ValueError('CATEGORY_IDENTITIES')
            groups[category]={'ids':sorted(ids),'received_at':now.isoformat(),'source':'CoinGecko /coins/markets','category':category,'order':'market_cap_desc','page':1,'per_page':250}
        except Exception as exc:
            state.setdefault('errors',{})[category]=type(exc).__name__
        else:state.setdefault('errors',{}).pop(category,None)
    state.update(groups=groups,cache_used=False,scope_global_rank_max=250,policy='EXCLUDE_STABLECOINS_AND_WRAPPED_TOKENS_V1')
    state['status']='VERIFIED' if valid_groups(state,now) else 'UNAVAILABLE'
    return state

def evaluate(catalog,state,now):
    if not valid_groups(state,now):
        return {r['id']:{'status':'UNVERIFIED','reasons':['CATEGORY_EVIDENCE_UNAVAILABLE_OR_EXPIRED']} for r in catalog}
    groups=state['groups']
    out={}
    for row in catalog:
        reasons=[k for k in CATEGORIES if row['id'] in groups[k]['ids']]
        out[row['id']]={'status':'EXCLUDED' if reasons else 'CATEGORY_FILTER_PASSED','reasons':reasons,'basis':'CoinGecko taxonomy; exchange ticker identity remains separate'}
    return out

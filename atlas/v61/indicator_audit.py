"""Independent numerical reconciliation; no claim of vendor or price authenticity."""
import copy,datetime as dt,hashlib,math
from decimal import Decimal as D,localcontext
from atlas.v61.analytics import canonical,validate_bars,boundary,stamp
VERSION='ATLAS_INDICATOR_AUDIT_V1'
FIELDS=('price','ema50','ema200','rsi14','macd','macd_signal','macd_histogram','atr14','vwap','relative_volume')
PRICE_FIELDS={'price','ema50','ema200','macd','macd_signal','macd_histogram','atr14','vwap'}
METHOD={'arithmetic':'70-digit Decimal on exact binary input floats; geometric weighted sums, not the production indicator routines',
 'ema':'SMA seed for EMA50/EMA200; EMA200 remains unavailable below 220 bars',
 'macd':'12/26 first-close seeds, 9 first-MACD seed; finite input history, not vendor warmup equivalence',
 'rsi_atr':'14-period SMA-seeded Wilder smoothing; flat RSI is ATLAS-defined 50; TR excludes first bar without previous close',
 'vwap':'Base-volume HLC3 weighting; UTC-day intraday window when present, otherwise last 24 bars; higher intervals use last 20 bars',
 'relative_volume':'Latest base volume divided by preceding 20-bar average',
 'scope':'Numerical values only. No verification of external publisher truth, BOS/FVG hypotheses, trading edge or probability.',
 'formula_sources':['https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/','https://www.tradingview.com/support/solutions/43000501823-average-true-range-atr/','https://www.tradingview.com/support/solutions/43000592270-exponential-moving-average/']}

def weighted(values,seed,alpha):
    """Closed-form geometric weights accumulated after removing the decay term."""
    q=1-alpha;power=D(1);total=seed;out=[seed]
    for value in values:
        power*=q;total+=alpha*value/power;out.append(power*total)
    return out

def reference(rows,tf,now):
    with localcontext() as ctx:
        ctx.prec=70
        a=[[r[0],*[D.from_float(float(v)) for v in r[1:]]] for r in rows];c=[r[4] for r in a]
        def mean(v):return sum(v,D(0))/D(len(v))
        def average(v,n):return weighted(v[n:],mean(v[:n]),D(2)/(n+1))[-1] if len(v)>=n else None
        def wilder(v):return weighted(v[14:],mean(v[:14]),D(1)/14)[-1]
        changes=[c[i]-c[i-1] for i in range(1,len(c))]
        gain=wilder([max(D(0),v) for v in changes]);loss=wilder([max(D(0),-v) for v in changes])
        rsi=D(50) if gain==loss==0 else D(100) if loss==0 else D(100)*gain/(gain+loss)
        tr=[max(a[i][2]-a[i][3],abs(a[i][2]-a[i-1][4]),abs(a[i][3]-a[i-1][4])) for i in range(1,len(a))]
        fast=weighted(c[1:],c[0],D(2)/13);slow=weighted(c[1:],c[0],D(2)/27)
        macd=[fast[i]-slow[i] for i in range(len(c))];signal=weighted(macd[1:],macd[0],D(2)/10)[-1]
        if tf in ('15M','1H','4H'):
            day=now.astimezone(dt.timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()*1000
            window=[r for r in a if r[0]>=day] or a[-min(24,len(a)):]
        else:window=a[-20:]
        volume=sum((r[5] for r in window),D(0));vwap=sum(((r[2]+r[3]+r[4])*r[5]/3 for r in window),D(0))/volume if volume else None
        average_volume=mean([r[5] for r in a[-21:-1]])
        values={'price':c[-1],'ema50':average(c,50),'ema200':average(c,200) if len(c)>=220 else None,'rsi14':rsi,'macd':macd[-1],'macd_signal':signal,'macd_histogram':macd[-1]-signal,'atr14':wilder(tr),'vwap':vwap,'relative_volume':a[-1][5]/average_volume if average_volume else None}
        result={k:float(v) if v is not None else None for k,v in values.items()}
        if any(v is not None and not math.isfinite(v) for v in result.values()):raise ValueError('REFERENCE_NONFINITE')
        return result

def reconcile(raw,tf,now,reported,freeze=False):
    if not isinstance(raw,list) or len(raw)>600:raise ValueError('AUDIT_INPUT_TOO_LARGE')
    rows=validate_bars(raw,tf,now)
    if len(rows)>300:raise ValueError('AUDIT_INPUT_TOO_LARGE')
    if not all(isinstance(reported.get(k),str) and 0<len(reported[k])<=100 for k in ('source','instrument')):raise ValueError('AUDIT_IDENTITY_MISSING')
    manifest={'schema':'ATLAS_INDICATOR_INPUT_V1','source':reported['source'],'instrument':reported['instrument'],'timeframe':tf,'as_of':boundary(now,tf).isoformat(),'rows':rows}
    input_sha=hashlib.sha256(canonical(manifest).encode()).hexdigest()
    expected=reference(rows,tf,now);checks={};price_scale=max(abs(float(r[i])) for r in rows for i in (1,2,3,4))
    for field in FIELDS:
        value=reported.get(field);target=expected[field]
        numeric=isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
        if target is None:
            checks[field]={'status':'EXPECTED_UNAVAILABLE' if value is None else 'MISMATCH','reported':value if numeric else None,'reference':None,'absolute_error':None,'tolerance':None}
        else:
            tolerance=128*math.ulp(price_scale if field in PRICE_FIELDS else max(1.,abs(target)))+abs(target)*1e-10
            error=abs(value-target) if numeric else None
            if error is not None and not math.isfinite(error):error=None
            checks[field]={'status':'PASS' if error is not None and error<=tolerance else 'MISMATCH','reported':value if numeric else None,'reference':target,'absolute_error':error,'tolerance':tolerance}
    expected_identity={'timeframe':tf,'closed_at':boundary(now,tf).isoformat(),'bars':len(rows)}
    identity={k:reported.get(k)==v for k,v in expected_identity.items()}
    failed=[k for k,v in checks.items() if v['status']=='MISMATCH']+[k for k,v in identity.items() if not v]
    audit={'schema':VERSION,'status':'PASS' if not failed else 'MISMATCH','evaluated_at':now.isoformat(),'input_sha256':input_sha,'source':reported['source'],'instrument':reported['instrument'],'timeframe':tf,'bars':len(rows),'closed_at':manifest['as_of'],'failed_fields':failed,'checks':checks,'identity_checks':identity,'method':METHOD,'frozen_input_available':freeze,'execution_authorized':False}
    if freeze:
        frozen={'input':manifest,'reported':{k:copy.deepcopy(reported.get(k)) for k in (*FIELDS,*expected_identity,'source','instrument')}}
        frozen['reported_sha256']=hashlib.sha256(canonical(frozen['reported']).encode()).hexdigest()
        audit['frozen_evidence']=frozen
    return audit

def reproduce(audit):
    if audit.get('schema')!=VERSION or not audit.get('frozen_input_available'):raise ValueError('AUDIT_FROZEN_INPUT_UNAVAILABLE')
    frozen=audit['frozen_evidence'];m=frozen['input'];reported=frozen['reported']
    if m.get('schema')!='ATLAS_INDICATOR_INPUT_V1' or hashlib.sha256(canonical(m).encode()).hexdigest()!=audit['input_sha256']:raise ValueError('AUDIT_INPUT_HASH')
    if hashlib.sha256(canonical(reported).encode()).hexdigest()!=frozen['reported_sha256']:raise ValueError('AUDIT_REPORTED_HASH')
    if reported.get('source')!=m['source'] or reported.get('instrument')!=m['instrument']:raise ValueError('AUDIT_IDENTITY')
    evaluated=stamp(audit.get('evaluated_at'))
    if evaluated is None or boundary(evaluated,m['timeframe']).isoformat()!=m['as_of']:raise ValueError('AUDIT_CUTOFF')
    calculated=reconcile(m['rows'],m['timeframe'],evaluated,reported,freeze=False)
    for k in ('status','input_sha256','source','instrument','timeframe','bars','closed_at','failed_fields','checks','identity_checks','method','execution_authorized'):
        if calculated[k]!=audit.get(k):raise ValueError('AUDIT_RESULT_MISMATCH')
    return calculated

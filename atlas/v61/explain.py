"""Read-only explanation of canonical checks; no new entry rule or probability."""
from atlas.v61.analytics import number

def explain(asset, checks):
    clock_keys=('snapshot_fresh','canonical_research','daily_220','current_4h','current_1h')
    fields={'rsi':'RSI','ema200':'EMA200','atr14':'ATR14','macd':'MACD','volume':'VOLUME'}
    observed={key:number(asset.get(key)) for key in fields}
    valid={key:value is not None and (0<=value<=100 if key=='rsi' else value>0 if key in ('ema200','atr14','volume') else True) for key,value in observed.items()}
    quality={**{key:checks.get(key) is True for key in clock_keys},**valid}
    side=asset.get('side');expected={'LONG':'BULLISH','SHORT':'BEARISH'}.get(side)
    evidence=[]
    for tf,field,check in [('1D','d1_trend','daily_220'),('4H','h4_trend','current_4h'),('1H','h1_trend','current_1h')]:
        value=asset.get(field)
        usable=checks.get(check) is True and value in ('BULLISH','BEARISH','NEUTRAL')
        evidence.append({'timeframe':tf,'trend':value,'usable':usable,'supports_direction':value==expected if usable and expected else None})
    usable=[row for row in evidence if row['usable']]
    confluence=round(100*sum(row['supports_direction'] is True for row in usable)/3,1) if expected and usable else None
    return {'data_quality_score':round(100*sum(quality.values())/len(quality),1),
            'data_quality_checks':quality,'confluence_score':confluence,
            'confluence_coverage':str(len(usable))+'/3','confluence_evidence':evidence,
            'indicator_evidence':[{'name':fields[key],'value':value if valid[key] else None,'source':asset.get('source'),'at':asset.get('candle_closed_at'),'status':'OBSERVED' if valid[key] else 'UNAVAILABLE_OR_INVALID'} for key,value in observed.items()],
            'score_notice':'Descriptive evidence coverage and directional agreement; neither a calibrated probability nor an entry authorization.'}

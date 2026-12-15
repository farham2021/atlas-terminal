"""Bounded free anonymous translation of public feed excerpts; never sends private user data."""
import hashlib,re,html
from atlas.v61.analytics import *
from atlas_core import get
from atlas_news_sources import SOURCES
from urllib.parse import urlsplit
DAILY_CHARACTER_BUDGET=4500

def verification(event,now):
    """Confirm only issuer-publication provenance, never forecast accuracy."""
    source=event.get('source');config=SOURCES.get(source)
    try:
        url=urlsplit(event.get('url') or '');host=url.hostname or ''
        official=bool(config and config[1] not in ('blocked','gdelt','dex','gecko','binance_data','tsetmc') and url.scheme=='https' and not url.username and not url.password and not url.port and (host==config[4] or host.endswith('.'+config[4])))
    except ValueError:official=False
    title=str(event.get('title_original') or event.get('_title') or '')
    speculative=bool(re.search(r'\b(?:rumou?r|reportedly|unconfirmed|could|forecast|prediction|alleged)\b|شایعه|احتمال|ممکن',title,re.I))
    at=stamp(event.get('published_at'));age=(now-at).total_seconds() if at else None
    valid_clock=event.get('clock')=='PUBLISHED' and event.get('verified',True) is True and age is not None and age>=0
    status='SPECULATIVE' if speculative else 'CONFIRMED' if official and valid_clock else 'UNVERIFIED'
    return {'verification_status':status,'verification_scope':'Publisher notice provenance only; claims and future market impact are not independently proven.',
            'verification_basis':'EXPLICIT_SPECULATIVE_WORDING' if speculative else 'ALLOWLISTED_ISSUER_AND_PUBLISHED_CLOCK' if official and valid_clock else 'NO_VERIFIED_ISSUER_PUBLICATION',
            'publication_age_seconds':age,'news_freshness':'FRESH' if age is not None and 0<=age<=7200 else 'STALE_OR_UNKNOWN',
            'credibility':'PRIMARY_PUBLISHER_METADATA' if official and valid_clock else 'AGGREGATED_OR_UNVERIFIED_PUBLICATION'}

def translate_events(events,previous,now,read=get):
    previous=previous or {};day=now.date().isoformat();cache=previous.get('cache') or {};used=previous.get('used_chars',0) if previous.get('day')==day else 0;output=[]
    def translate(text):
        nonlocal used
        text=html.unescape(re.sub(r'<[^>]+>',' ',str(text or ''))).strip()
        if not text:return None,'NO_SOURCE_TEXT'
        letters=re.findall(r'[^\W\d_]',text,flags=re.UNICODE)
        persian=[c for c in letters if '\u0600'<=c<='\u06ff']
        if letters and len(persian)/len(letters)>=.5:return text,'ORIGINAL_PERSIAN_SCRIPT_LANGUAGE_UNREVIEWED'
        text=text[:350]
        while len(text.encode())>480:text=text[:-1]
        key=hashlib.sha256(text.encode()).hexdigest()
        if key in cache:return cache[key]['fa'],'CACHED_MACHINE_TRANSLATION'
        if used+len(text)>DAILY_CHARACTER_BUDGET:return None,'FREE_DAILY_BUDGET_PENDING'
        used+=len(text)
        try:
            result=read('https://api.mymemory.translated.net/get',{'q':text,'langpair':'en|fa','mt':'1'})
            value=html.unescape(str((result.get('responseData') or {}).get('translatedText') or ''))
            if result.get('responseStatus')!=200 or result.get('quotaFinished') is True or not re.search(r'[\u0600-\u06ff]',value) or len(value)>2000:raise ValueError('TRANSLATION_NOT_VERIFIED')
            cache[key]={'fa':value,'at':now.isoformat()};return value,'MACHINE_TRANSLATION_UNREVIEWED'
        except Exception:return None,'TRANSLATION_UNAVAILABLE'
    for e in sorted(events,key=lambda x:x.get('published_at',''),reverse=True)[:45]:
        original=e.get('title_original') or e.get('_title');summary=e.get('summary_original')
        title_fa,title_status=translate(original);summary_fa,summary_status=translate(summary)
        output.append({**e,**verification(e,now),'title_original':original,'summary_original':summary,'title_fa':title_fa,'summary_fa':summary_fa,'translation_status':title_status,'summary_translation_status':summary_status,'translation_provider':'MyMemory free anonymous; machine output requires review','urgency':'ELEVATED_REVIEW' if e.get('event') in ('DELISTING','TRADING_SUSPENSION','MONETARY_POLICY') else 'WATCH','impact_direction':e.get('direction','NEUTRAL'),'direction_basis':'conservative event rules; not calibrated probability','execution_authorized':False})
    latest=sorted(cache.items(),key=lambda kv:kv[1]['at'])[-500:]
    return output,{'day':day,'used_chars':used,'daily_budget':DAILY_CHARACTER_BUDGET,'cache':dict(latest)}

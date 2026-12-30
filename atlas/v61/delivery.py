"""V6.1 research transition notices. Claims persist before outbound delivery; ambiguous sends never retry."""
import argparse,datetime as dt,json,pathlib,subprocess
from atlas.v61.analytics import canonical,envelope,unpack,recent,stamp
from atlas_news_delivery import configured,send
from atlas.v61.reference_gate import review_current
from atlas.v61.continuity import check_publication

def candidates(current,previous):
    previous=previous or {};old={r['symbol']:r for r in previous.get('diagnostics',[])};out=[]
    for r in current.get('diagnostics',[]):
        was=old.get(r['symbol'],{}).get('state')
        if r['state']=='REVIEW' and was!='REVIEW':out.append({'id':'review:'+r['symbol']+':'+current['generated_at'],'symbol':r['symbol'],'type':'RESEARCH_REVIEW','text':'ATLAS V6.1 · بررسی پژوهشی '+r['symbol']+'\nشروط داده تکمیل شده‌اند؛ مجوز معامله یا سیگنال تأییدشده نیست.\n'+current['generated_at']})
        elif was=='REVIEW' and r['state']!='REVIEW':out.append({'id':'withdraw:'+r['symbol']+':'+current['generated_at'],'symbol':r['symbol'],'type':'REVIEW_WITHDRAWN','text':'ATLAS V6.1 · لغو اعتبار بررسی '+r['symbol']+'\n'+', '.join(r['reasons'])+'\n'+current['generated_at']})
    present={r['symbol'] for r in current.get('diagnostics',[])}
    for symbol,r in old.items():
        if r.get('state')=='REVIEW' and symbol not in present:
            out.append({'id':'withdraw:'+symbol+':'+current['generated_at'],'symbol':symbol,'type':'REVIEW_WITHDRAWN','text':'ATLAS · لغو اعتبار بررسی '+symbol+'؛ داده معتبر نماد در فید جدید موجود نیست.\n'+current['generated_at']})
    oldrecords={r['id']:r for r in (previous.get('forward') or {}).get('records',[])}
    for r in current.get('forward',{}).get('records',[]):
        if r['status']=='CLOSED' and oldrecords.get(r['id'],{}).get('status')!='CLOSED':out.append({'id':'closed:'+r['id'],'symbol':r['symbol'],'type':'PAPER_CLOSED','text':f"ATLAS V6.1 · بسته‌شدن معامله مجازی {r['symbol']}\nPNL خالص سناریویی: {r['realized_pnl']:.4f} USD\nعلت: {r.get('exit_reason')}\n{r.get('closed_at')}\nاجرای واقعی نیست؛ هزینه‌ها فرضی‌اند."})
    return out

def queued_events(events,pending,now):
    pending=dict(pending or {})
    for event in events:
        if event['type'] in ('RESEARCH_REVIEW','REVIEW_WITHDRAWN'):
            pending={k:e for k,e in pending.items() if not (e.get('symbol')==event['symbol'] and e.get('type') in ('RESEARCH_REVIEW','REVIEW_WITHDRAWN') and e['type']!=event['type'])}
        if event['id'] not in pending:
            ttl=86400 if event['type']=='PAPER_CLOSED' else 1800
            pending[event['id']]={**event,'expires_at':(now+dt.timedelta(seconds=ttl)).isoformat()}
    active={k:e for k,e in pending.items() if stamp(e.get('expires_at')) and now<stamp(e['expires_at'])}
    return active,len(pending)-len(active)

def still_valid(event,payload,now):
    if event.get('type') != 'RESEARCH_REVIEW':
        return True
    rows=[r for r in payload.get('diagnostics',[]) if r.get('symbol')==event.get('symbol')]
    return len(rows)==1 and review_current(rows[0],payload,now)

def packets(events,limit=3500):
    """Never claim an event whose text is absent from the message; UTF-16 budget."""
    batches=[];batch=[];text=''
    for e in events:
        value=e['text']
        if len(value.encode('utf-16-le'))//2>limit:raise ValueError('EVENT_TEXT_TOO_LONG')
        trial=text+('\n\n' if text else '')+value
        if len(trial.encode('utf-16-le'))//2>limit:
            batches.append((batch,text));batch=[];text=''
        batch.append(e);text+=('\n\n' if text else '')+value
    if batch:batches.append((batch,text))
    return batches

def main():
    a=argparse.ArgumentParser();a.add_argument('--current',required=True);a.add_argument('--previous',required=True);a.add_argument('--repo',required=True);args=a.parse_args();path=pathlib.Path(args.current);p=unpack(json.loads(path.read_text()),'ATLAS_V61_V1',dt.datetime.now(dt.timezone.utc),1800)
    # The publish worktree is fetched again after the long collection step.
    # Check its actual parent before claiming an event or contacting any channel.
    old=check_publication(pathlib.Path(args.previous),pathlib.Path(args.repo),p,dt.datetime.now(dt.timezone.utc))
    if p['service_observations']['status']=='RECORDING':
        sidecar=path.with_name('service-observations.json')
        if not sidecar.is_file() or canonical(json.loads(sidecar.read_bytes()))!=canonical(p['service_observations']):
            raise ValueError('SERVICE_SIDECAR_MISMATCH')
    root=pathlib.Path(args.repo);claims_path=root/'delivery-claims.json';claims=json.loads(claims_path.read_text()) if claims_path.exists() else {'schema':'ATLAS_V61_DELIVERY_CLAIMS_V1','claims':{}};state={'channels':{},'events':[]};events=candidates(p,old)
    claims['outbox'],expired=queued_events(events,claims.get('outbox'),dt.datetime.now(dt.timezone.utc))
    now=dt.datetime.now(dt.timezone.utc)
    invalid=[k for k,e in claims['outbox'].items() if not still_valid(e,p,now)]
    for key in invalid:del claims['outbox'][key]
    state['expired_events']=expired
    state['withdrawn_before_delivery']=len(invalid)
    def checkpoint():
        claims_path.write_text(canonical(claims));subprocess.run(['git','-C',str(root),'add','delivery-claims.json'],check=True)
        changed=subprocess.run(['git','-C',str(root),'diff','--cached','--quiet']).returncode
        if changed:
            subprocess.run(['git','-C',str(root),'-c','user.name=ATLAS','-c','user.email=github-actions[bot]@users.noreply.github.com','commit','-m','Claim V6.1 research notification before delivery'],check=True,stdout=subprocess.DEVNULL)
            subprocess.run(['git','-C',str(root),'push','origin','HEAD:refs/heads/atlas-v61-feed'],check=True,stdout=subprocess.DEVNULL)
    for channel in ('telegram','ntfy'):
        cfg=configured(channel)
        if not cfg:state['channels'][channel]={'status':'NOT_CONFIGURED'};continue
        waiting=[e for e in claims['outbox'].values() if channel+':'+e['id'] not in claims['claims']]
        todo=waiting[:8]
        if not todo:state['channels'][channel]={'status':'NO_NEW_EVENTS','last_receipt':(old.get('delivery',{}).get('channels',{}).get(channel) or {}).get('last_receipt')};continue
        valid=[]
        for e in todo:
            try:packets([e]);valid.append(e)
            except ValueError:
                claims['claims'][channel+':'+e['id']]={'status':'REJECTED_LOCAL_OVERSIZE_NOT_SENT','at':p['generated_at']}
                state['events'].append({'symbol':e['symbol'],'type':e['type'],'channel':channel,'status':'REJECTED_LOCAL_OVERSIZE_NOT_SENT'})
        if not valid:
            state['channels'][channel]={'status':'REJECTED_LOCAL_OVERSIZE_NOT_SENT','last_receipt':None,'deferred_events':len(waiting)-len(todo)}
            checkpoint();continue
        receipts=[];statuses=[]
        for batch,message in packets(valid):
            for e in batch:claims['claims'][channel+':'+e['id']]={'status':'CLAIMED_NO_AUTOMATIC_RETRY','at':p['generated_at']}
            checkpoint()
            # The claim checkpoint itself can straddle the hourly close.
            at=dt.datetime.now(dt.timezone.utc)
            if all(still_valid(event,p,at) for event in batch):
                status,receipt=send(channel,cfg,message)
            else:
                status,receipt='EXPIRED_BEFORE_SEND',None
                survivors=[event for event in batch if still_valid(event,p,at)]
                if survivors:
                    status,receipt=send(channel,cfg,packets(survivors)[0][1])
            for e in batch:
                valid_event=still_valid(e,p,at)
                claims['claims'][channel+':'+e['id']].update(status=status if valid_event else 'EXPIRED_BEFORE_SEND',receipt=receipt if valid_event else None)
            checkpoint();statuses.append(status);receipts.append(receipt)
            state['events'].extend({'symbol':e['symbol'],'type':e['type'],'channel':channel,'status':claims['claims'][channel+':'+e['id']]['status']} for e in batch)
        state['channels'][channel]={'status':statuses[0] if len(set(statuses))==1 and len(valid)==len(todo) else 'PARTIAL_DELIVERY','last_receipt':receipts[-1],'receipts':receipts,'deferred_events':len(waiting)-len(todo),'checked_at':dt.datetime.now(dt.timezone.utc).isoformat()}
    checkpoint()  # Persist deferred and expired queue transitions even without a send.
    p['delivery']=state;path.write_text(canonical(envelope(p)));print('V61_DELIVERY '+canonical(state))
if __name__=='__main__':main()

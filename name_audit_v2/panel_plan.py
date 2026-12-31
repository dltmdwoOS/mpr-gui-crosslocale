"""Unified new-device panel. Within a model only, pool exact media + MCQ aliases before scheduling.
The old RTX rows remain separately addressable. No answer signal controls ordering or inclusion.
"""
from base import *
from layout import lock
from historical import HIST, MODELS
from build import stems
from collections import defaultdict,Counter
import sys
from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT
ARMS={'rel':list('ORCF'),'expa':list('OTR'),'stem':['O','R_stem','R_opts','R'],'OT':['O','T']}
TARGET=X/'panel'
BATCH={m:(4 if m in [QW,IV,MODELS[1]] else 1) for m in MODELS}
def entries(r,z):
    x=r[z]
    for a in ARMS['rel']:yield 'rel',a,x[a]
    if r['split']=='dev':
        for a in ARMS['expa']:yield 'expa',a,x[a]
        for a,t in stems(x).items():yield 'stem',a,t
    if r['split']=='follow':
        for a in ARMS['OT']:yield 'OT',a,x[a]
def ident(r,t):return sha(pack([r['sha'],join(t)]))
def build(folder='final'):
    assert __debug__
    meta=read(X/folder/'counts.json')
    assert meta['review']==lock()
    path=X/('panel' if folder=='final' else 'partial_panel')
    path.mkdir(exist_ok=True)
    variants={}
    edges=[]
    linux=[]
    important=set()
    eligible=set()
    first=set()
    alias_by=Counter()
    pending=[]
    for r in objs(X/folder/'pairs.jsonl.gz'):
        k=r['id']
        prior={(s,a):v for s,a,v in entries(r,'v1')}
        if any(t is None for s,a,t in entries(r,'v2')):pending.append(k)
        changed=any(t and prior[s,a]!=t for s,a,t in entries(r,'v2'))
        if 'linux_T0' in r:
            v=r['linux_T0']
            if v is not None:
                d=ident(r,v)
                values=[r['sha'],join(v)]
                if d in variants:assert variants[d][:2]==values
                else:variants[d]=[*values,r['asset'],r['gold1'],k,'T0']
                important.add(d)
                linux.append([k,d])
        for s,a,t in entries(r,'v2'):
            old=ident(r,prior[s,a])
            new=ident(r,t) if t else None
            edges.append((k,s,a,old,new))
            alias_by[s]+=1
            for d,w in ((old,prior[s,a]),(new,t)):
                if not w:continue
                values=[r['sha'],join(w)]
                if d in variants:assert variants[d][:2]==values
                else:variants[d]=[*values,r['asset'],r['gold1'],k,a]
                if changed:important.add(d)
                if r['keep'] and (s!='rel' or r['eligible1']):eligible.add(d)
                if s=='rel' and r['diagonal'] and r['index'] in (2,5,8,10,11,12):first.add(d)
    assert sum(alias_by.values())==52572+14220+18960+12400,alias_by
    keys0=sorted(variants,key=lambda d:sha('control42/'+d))
    ct=[d for d in keys0 if d in first-important][:16]
    assert len(ct)==16
    order=ct+sorted(set(variants)-set(ct),key=lambda d:(d not in important,d not in eligible,variants[d][0],sha(d+'42')))
    assert len(order)==len(set(order))==len(variants)
    slots={d:i for i,d in enumerate(order)}
    edges2=[[k,s,a,slots[old],slots.get(new)] for k,s,a,old,new in edges]
    def store(path0,data):
        tmp=path0.with_suffix('.tmp')
        writejsonl(tmp,data)
        if path0.exists() and folder=='final' and any(path.glob('*/predictions.sqlite')):
            assert filehash(path0)==filehash(tmp)
        tmp.replace(path0)
    store(path/'requests.jsonl',([d,*variants[d]] for d in order))
    store(path/'aliases.jsonl',edges2)
    store(path/'linux.jsonl',([k,slots[d]] for k,d in linux))
    common=dict(review=meta['review'],logical_per_version=dict(alias_by),physical=len(order),
                changed_stratum=len(important),control_slots=len(ct),pending=len(pending),
                linux_before=len(linux),linux_sha=filehash(path/'linux.jsonl'),
                aliases_sha=filehash(path/'aliases.jsonl'),requests_sha=filehash(path/'requests.jsonl'))
    plans=[]
    print(now(),folder,common)
    for m in MODELS:
        rows=read(HIST/m/'manifest.json')
        cfg=rows[0]['cfg']
        assert all(r['cfg']==cfg and r['system']==ENGLISH_FIXED_PROMPT and r['seed'] in [None,42] for r in rows)
        b=BATCH[m]
        plan=dict(**common,model=m,model_spec=cfg,system=ENGLISH_FIXED_PROMPT,batch=b,groups=(len(order)+b-1)//b,
              seed=42,device='cuda:0',protocol='new_paired_native_panel',old_batches=[r['batch'] for r in rows],
              old_device=rows[0]['gpu'],old_results_used_in_new_panel=0,preprocessor=cfg['processor_profile'],
              order_sha=sha(pack([order[j:j+b] for j in range(0,len(order),b)])))
        dest=path/m
        dest.mkdir(exist_ok=True)
        if (dest/'predictions.sqlite').exists():assert read(dest/'plan.json')==plan
        save(dest/'plan.json',plan)
        plans.append(plan)
    return plans
if __name__=='__main__':build('partial' if '--partial' in sys.argv else 'final')

"""Frozen, outcome-independent schedule for the full paired B200 panel.

The original 4090 batch IDs are re-derived. The new panel is never stitched into them.
The canonical observation remains one pair/condition, even for an identical physical input.
"""
from base import *
from historical import records,HIST,MODELS
from panel_plan import TARGET
from collections import Counter,defaultdict
from layout import lock
from pathlib import Path
from itertools import permutations
import argparse, sys

def slots():
    return list(objs(TARGET/'requests.jsonl'))
def members():
    return {(p,g,a):(s,t) for p,g,a,s,t in objs(TARGET/'aliases.jsonl')}
def batches(m):
    """Rebuild the original ordered batch including canonical IDs of reused rows."""
    for f in read(HIST/m/'manifest.json'):
        path=HIST/m/f['compact']
        assert filehash(path)==f['digest']
        groups=defaultdict(dict)
        for r in records(path):
            b=r['batch']
            if r['src_id']==r['input_id']:
                assert r['src_id'] not in groups[b]
                groups[b][r['src_id']]=r
        assert len(groups)==f['batches'] and sum(map(len,groups.values()))==f['physical']
        for b,batch in groups.items():
            assert sha(json.dumps(list(batch),sort_keys=True,ensure_ascii=False))==b,(m,f['compact'],b)
            rows=list(batch.values())
            assert all(r['size']==len(batch) for r in rows)
            yield f,b,rows
def batch_digest(indices,table):
    return sha(pack([(i,table[i][0],table[i][1])for i in indices]))
def historic(m,table,idx):
    checks,results={},[]
    masks=defaultdict(set)
    candidates=defaultdict(list)
    per=defaultdict(Counter)
    for f,b,batch in batches(m):
        ids=[idx[r['id'],f['kind'],r['arm']] for r in batch]
        slots=[s for s,t in ids]
        distinct=[s!=t for s,t in ids]
        affected=any(distinct)
        assertions=per[f['compact']]
        assertions['original_batch_count']+=1
        assertions['ordered_physical']+=len(slots)
        assertions['affected_batch_count']+=affected
        assertions['changed_physical']+=sum(distinct)
        assertions['affected_batch_rows']+=affected*len(slots)
        for (s,t),r in zip(ids,batch,strict=True):
            assert checks.setdefault(s,r['rendered'])==r['rendered']
            if s!=t:masks[s].add(b)
        if not affected and len(batch)==f['batch']:
            entry=dict(old_batch=b,run=f['compact'],slots=slots,
                       original=[dict(label=r['answer'],first=r['first'],prompt=r['rendered']) for r in batch])
            candidates[f['compact']].append(entry)
    # Eight physical examples per original run where available, entire batches. No score used.
    for f,parents in sorted(candidates.items()):
        parents.sort(key=lambda t:sha('old-controls-20261109/'+t['old_batch']))
        c=0
        for z in parents:
            results.append(z)
            c+=len(z['slots'])
            if c>=8:break
    return dict(model=m,verified={f:dict(v)for f,v in per.items()},controls=results,
                prompts=len(checks),hash=sha(pack(sorted(checks.items())))),checks
def arrange(table,idx,per_stratum=8):
    images=defaultdict(list)
    for j,(d,h,t,asset,gold,p,a) in enumerate(table):
        assert d==sha(pack([h,t])) and t
        images[h].append(j)
    for h,group in images.items():
        first=table[group[0]]
        path=RAW/'images'/first[3]
        assert path.resolve().is_relative_to(ROOT.parent) and filehash(path)==h
    # Independent of any outcomes: calibration is balanced by target locale and
    # includes both old, modified, and unchanged inputs in their original proportions per stratum.
    edited=set()
    eligible=defaultdict(set)
    original=set()
    for (p,g,a),(b,c) in idx.items():
        assert c is not None
        original.add(b)
        if b!=c:edited.update((b,c))
    for j,r in enumerate(table):
        _,q,l=keys(r[5])
        if q==l:continue
        flag=('before' if j in original else 'after') if j in edited else 'unchanged'
        eligible[l,flag].add(j)
    probes=[]
    for combo,ss in sorted(eligible.items()):
        assert len(ss)>=per_stratum,combo
        probes+=sorted(ss,key=lambda j:sha('test-control-20261109/'+table[j][0]))[:per_stratum]
    assert len(probes)==144
    trial=set(probes)|set(range(16))
    assert len(trial)==160
    changed_img={table[j][1] for j in edited}
    test_img={table[j][1] for j in trial}
    group_order=sorted(images,key=lambda h:(h not in test_img,h not in changed_img,sha('image_order/'+h)))
    layouts=[]
    for i,h in enumerate(group_order):
        values=sorted(images[h],key=lambda j:(len(table[j][2]),table[j][0]))
        check=[j for j in values if j in trial]
        layouts.append(dict(n=i,sha=h,slots=values,checks=check,digest=batch_digest(values,table),
                            changed=h in changed_img))
    return layouts
def schedule():
    tag=lock()
    rows=slots()
    idx=members()
    assert len(idx)==98152
    assert len(rows)==len({r[0]for r in rows})
    plan=read(N/'rerun_plan.json')
    for m in MODELS:
        q=plan['panel'][m]
        assert q['review']==tag and q['pending']==0
        assert q['requests_sha']==filehash(TARGET/'requests.jsonl')
        assert q['aliases_sha']==filehash(TARGET/'aliases.jsonl') and q['linux_sha']==filehash(TARGET/'linux.jsonl')
    layout=arrange(rows,idx)
    assert sorted(i for v in layout for i in v['slots'])==list(range(len(rows)))
    assert all(bool(v['checks'])==(j<sum(bool(t['checks'])for t in layout)) for j,v in enumerate(layout))
    audit={}
    visits=[]
    for m in MODELS:
        old,checks=historic(m,rows,idx)
        base=TARGET/m
        visits.extend(dict(model=m,archive=k,**v) for k,v in old['verified'].items())
        file=base/'historic_prompts.jsonl'
        writejsonl(file,sorted(checks.items()))
        save(base/'historic_checks.json',old)
        audit[m]=dict(old_checked=old['prompts'],old_sha=filehash(base/'historic_checks.json'),
                      prompts_sha=filehash(file),native=sum(len(b['slots'])for b in old['controls']))
        print(now(),m,audit[m],flush=True)
    writejsonl(TARGET/'screens.jsonl',layout)
    writecsv(N/'historic_batches.csv',visits)
    stats=dict(review=tag,screens=len(layout),slots=len(rows),changed_groups=sum(v['changed']for v in layout),
               probe_n=sum(len(v['checks'])for v in layout),probe_groups=sum(bool(v['checks'])for v in layout),
               ordered_sha=filehash(TARGET/'screens.jsonl'),old=audit,preflight=filehash(N/'rerun_plan.json'))
    write=N/'schedule.json'
    if write.exists() and any(TARGET.glob('*/predictions.sqlite')):assert stats==read(write)
    save(write,stats)
    print(now(),{k:v for k,v in stats.items()if k!='old'},flush=True)
if __name__=='__main__':schedule()

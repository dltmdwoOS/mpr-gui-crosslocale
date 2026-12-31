"""Construct and freeze the per-model 2.4 replay before requesting any new answers."""
from base import *
import panel_schedule as sched
import panel_plan as p23
from historical import HIST, MODELS
from compile24 import output,universe
from revise import Y,OUT
from topup import MAP,FINAL,JOBS,lock
from build import stems,cross,FIVE
from collections import Counter,defaultdict
import sys,bridge24
import permutation24 as pr
import retry24
TARGET=Y/'panel'
def source_fields(r,a,study):
    return stems(r)[a] if study=='stem' else r[a]
def panel(partial=False):
    path=Y/'partial_panel' if partial else TARGET
    path.mkdir(exist_ok=True)
    data=output(partial)
    info=read(data/'counts.json')
    assert info['review']==lock()
    pool={}
    def add(r,t,a):
        if t is None:return
        text=join(t)
        h=r['sha']
        d=sha(pack([h,text]))
        first=pool.setdefault(d,[d,h,text,r['asset'],r['gold1'],r['id'],a])
        assert first[1:3]==[h,text]
        return d
    alias=[]
    maps=list(objs(MAP))
    extra=[]
    linux=[]
    edits=Counter()
    checked=set()
    diag=set()
    lag=[]
    retry=retry24.inputs(partial)
    retry_slots=[]
    for r,b in zip(objs(data/'pairs.jsonl.gz'),objs(X/'final/pairs.jsonl.gz'),strict=True):
        k=r['id']
        assert k==b['id'] and b['v1']==r['v1'] and r['sha']==b['sha']
        if 'linux_T0'in r and r['linux_T0']:linux.append([k,add(r,r['linux_T0'],'T0')])
        if k in retry:
            subset,x,y=retry[k]
            retry_slots.append((k,subset,add(r,x,'T_retry'),add(r,y,'T_retry')))
        choice=pr.repair(r,maps[r['index']]) if pr.applies(r) else None
        for study,a,t in p23.entries(r,'v1'):
            before=add(r,t,a)
            post=add(r,source_fields(r['v2'],a,study),a)
            edge=add(r,source_fields(r['edge'],a,study),a)
            prev=add(r,source_fields(b['v2'],a,study),a)
            if r['diagonal'] and r['index'] in (2,8,10,11,12,13,15):diag.add(before)
            alias.append([k,study,a,before,post])
            lag.append([k,study,a,prev,edge])
            if choice is not None:extra.append((k,study,a,add(r,source_fields(choice,a,study),a)))
            edits[study,a,'logical']+=1
            edits[study,a,'pending']+=post is None
            edits[study,a,'text']+=post is not None and before!=post
            edits[study,a,'extension']+=post is not None and post!=edge
            edits[study,a,'rescored']+=r['gold1']!=r['gold2'] and r['keep']
            if before!=post:checked.update([before,post])
    first=sorted(diag-checked,key=lambda x:sha('control42/'+x))[:16]
    assert len(first)==16
    order=first+sorted(pool.keys()-set(first),key=lambda x:(x not in checked,pool[x][1],sha(x+'42')))
    loc=dict(zip(order,range(len(order))))
    assert len(loc)==len(pool)
    def store(name,rows):
        dst=path/(name+'.jsonl')
        tmp=dst.with_suffix('.tmp')
        writejsonl(tmp,rows)
        if dst.exists() and not partial:assert filehash(tmp)==filehash(dst)
        tmp.replace(dst)
        return filehash(dst)
    def toslots(rows):
        for k,study,a,b,c in rows:yield [k,study,a,loc[b],loc.get(c)]
    sha1=store('requests',(pool[t] for t in order))
    sha2=store('aliases',toslots(alias))
    sha3=store('linux',([k,loc[t]]for k,t in linux))
    sha4=store('layers',toslots(lag))
    sha5=store('choice',([k,t,a,loc.get(j)]for k,t,a,j in extra))
    sha6=store('retry',([k,s,loc[i],loc.get(j)] for k,s,i,j in retry_slots))
    n_missing=sum(t is None for *_,t in alias)
    assert len(alias)==len({tuple(x[:3]) for x in alias})==98152
    tally=dict(Counter(r[1]for r in alias))
    assert tally==dict(rel=52572,expa=14220,stem=18960,OT=12400)
    if not partial and n_missing:
        assert sum(info['rows'][s+'_T_missing'] for s in ('dev','follow'))==n_missing
    plans={}
    for m in MODELS:
        template=read(X/'panel'/m/'plan.json')
        keys0=['model','model_spec','system','seed','device','old_batches','old_device','old_results_used_in_new_panel','preprocessor']
        model=path/m
        model.mkdir(exist_ok=True)
        d=dict(**{k:template[k]for k in keys0},review=info['review'],physical=len(pool),
            logical_per_version=tally,logical_per_layer=sum(tally.values()),pending=n_missing,
            requests_sha=sha1,aliases_sha=sha2,linux_sha=sha3,layers_sha=sha4,choice_sha=sha5,choice_logical=len(extra),
            retry_sha=sha6,retry_logical=len(retry_slots),
            protocol='paired_B200_v24',linux_before=len(linux),version_order=['v1','v2','v23','edge'],
            reuse_old_predictions=0,screens=len({r[1] for r in pool.values()}),probe=160,
            max_batch=10,suffix_tokens=1792)
        p=model/'plan.json'
        if p.exists() and not partial:assert d==read(p)
        save(p,d)
        plans[m]=d
    table=[dict(experiment=k,condition=a,**{n:edits[k,a,n]for n in ['logical','text','extension','pending','rescored']})
                   for k,a in sorted(set((k,a)for k,a,c in edits))]
    writecsv((path if partial else OUT)/'logical_inputs.csv',table)
    print(now(),'panel',len(pool),n_missing,tally,flush=True)
    return plans
def prepare_plan(partial=False):
    tag=lock()
    data=output(partial)
    scope=universe(partial)
    changes=pr.write(scope)
    budget={}
    for model,rate in [(QW,1.85),(IV,1.26)]:
        s=bridge24.plan(model,partial)
        bridge24.write(s)
        assert s.stamp==read(s.dest/'plan.json')
        assert s.stamp['counts']['eligible']==sum(r['split']=='follow' and r['primary2'] for r in scope.values())
        budget[model]=s.stamp
        print(now(),model,s.ctr,flush=True)
    plans=panel(partial)
    box=Y/'partial_panel' if partial else TARGET
    entries=list(objs(box/'requests.jsonl'))
    # Verify each mapping in both directions by fields, without trusting the digest table.
    seen=set()
    valid=set()
    prev={r['id']:r for r in objs(X/'final/pairs.jsonl.gz')}
    for alias,stage in zip(objs(box/'aliases.jsonl'),objs(box/'layers.jsonl'),strict=True):
        k,t,a,old,new=alias
        assert [k,t,a]==stage[:3] and (k,t,a) not in seen
        seen.add((k,t,a))
        r=scope[k]
        for v,j in [(r['v1'],old),(r['v2'],new),(prev[k]['v2'],stage[3]),(r['edge'],stage[4])]:
            text=stems(v)[a]if t=='stem' else v[a]
            if not text:assert j is None
            else:
                d,media,word,asset,*_=entries[j]
                assert d==sha(pack([r['sha'],join(text)])) and media==r['sha'] and word==join(text)
                valid.add(j)
    for k,j in objs(box/'linux.jsonl'):
        assert entries[j][1:3]==[scope[k]['sha'],join(scope[k]['linux_T0'])]
        valid.add(j)
    maps=list(objs(MAP))
    for k,t,a,j in objs(box/'choice.jsonl'):
        r=scope[k]
        z=pr.repair(r,maps[r['index']])
        text=source_fields(z,a,t)
        if not text:assert j is None
        else:
            assert entries[j][1:3]==[r['sha'],join(text)]
            valid.add(j)
    retry=retry24.inputs(partial)
    for k,subset,x,y in objs(box/'retry.jsonl'):
        assert retry[k][0]==subset
        for j,t in zip((x,y),retry[k][1:],strict=True):
            if t is None:assert j is None
            else:
                assert entries[j][1:3]==[scope[k]['sha'],join(t)]
                valid.add(j)
    assert valid==set(range(len(entries))) and len(seen)==98152
    for k in s.universe:
        r=scope[k]
        if r['primary2']:
            for a in FIVE:assert ('v2',k,a) in s.pointers
    d=dict(status='partial_pending_translation'if partial else 'CPU_verified_before_inference',
        pins=[DEV,ARC,DIST],review=tag,control=read(N/'rerun_plan.json')['bridge'],
        selection=read(data/'counts.json'),translation=read(OUT/('translation_plan_241.json' if partial else 'translation_receipt.json')),
        bridge=budget,panel=plans,
        calibration='160 fresh adapter comparisons/model plus historical controls. Hashes exact, label and first >=98%.',
        choice=dict(total=len(changes),changed=sum(z['changes']for z in changes),map=filehash(OUT/'choice_identity.csv')),
        versions='Historical batches are used only in the matched bridge. The B200 panel is a separate four-layer replay.',
        review_effects='Keep old and common masks. Drop no row by solver response.',
        resources='One model, single MIG. Disk reserve >=15 GiB. Check available VRAM and RAM on the actual device.',
        sources={f:filehash(N/f) for f in ('compile24.py','plan24.py','bridge24.py','solver.py','paired.py','REVISION_KO.md','permutation24.py','CHOICE_KO.md','retry24.py','topup.py','translate24.py','RETRY_KO.md')})
    goal=data if partial else OUT
    path=goal/'rerun_plan.json'
    if path.exists() and not partial:assert read(path)==d
    save(path,d)
    if not partial:save(FINAL/'rerun_plan.json',d)
    return d
def schedule():
    tag=lock()
    target=TARGET
    table=list(objs(target/'requests.jsonl'))
    idx={(k,t,a):(b,c)for k,t,a,b,c in objs(target/'aliases.jsonl')}
    info=read(OUT/'rerun_plan.json')
    assert info['review']==tag and info['status']=='CPU_verified_before_inference'
    # A first-attempt parse failure has no scored T input. Preserve old rows and
    # mark the missing T, without turning test outputs into a fallback.
    safe={k:(x,x if y is None else y)for k,(x,y)in idx.items()}
    layout=sched.arrange(table,safe)
    assert sorted(j for v in layout for j in v['slots'])==list(range(len(table)))
    changes=[]
    audit={}
    for model in MODELS:
        cfg=info['panel'][model]
        loc=target/model
        assert cfg==read(loc/'plan.json')
        stats,d=sched.historic(model,table,idx)
        changes.extend(dict(model=model,archive=f,**j)for f,j in stats['verified'].items())
        f=loc/'historic_prompts.jsonl'
        writejsonl(f,sorted(d.items()))
        save(loc/'historic_checks.json',stats)
        audit[model]=dict(old_checked=stats['prompts'],old_sha=filehash(loc/'historic_checks.json'),
                      prompts_sha=filehash(f),native=sum(len(b['slots'])for b in stats['controls']))
        print(now(),model,audit[model],flush=True)
    writejsonl(target/'screens.jsonl',layout)
    writecsv(OUT/'historic_batches.csv',changes)
    meta=dict(review=tag,screens=len(layout),slots=len(table),changed_groups=sum(v['changed']for v in layout),
        probe_n=sum(len(v['checks'])for v in layout),probe_groups=sum(bool(v['checks'])for v in layout),
        ordered_sha=filehash(target/'screens.jsonl'),old=audit,preflight=filehash(OUT/'rerun_plan.json'))
    dst=OUT/'schedule.json'
    if dst.exists():assert read(dst)==meta
    save(dst,meta)
    print(now(),{k:v for k,v in meta.items()if k!='old'},flush=True)
if __name__=='__main__':
    dry='--partial'in sys.argv
    prepare_plan(dry)
    if not dry:schedule()

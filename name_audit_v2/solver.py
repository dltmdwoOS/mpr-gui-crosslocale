"""Versioned factorial replay, preserving the original seed, within-ID aliases and batch ordering."""
from base import *
from layout import lock
from build import FIVE,cross
import sys,time,sqlite3,argparse
from contextlib import closing
from types import SimpleNamespace
from followup_rel_4lang.method_dev.rel_bridge import queue as old
from followup_rel_4lang.method_dev.rel_bridge.runner import contract,guard,spec,snapshot,ENGLISH_FIXED_PROMPT
from mpr_crosslocale.inference.answer_parser import parse_label
def batches(rows,arms=FIVE):
    jobs=[]
    aliases={}
    for i,row in enumerate(rows):
        seen={}
        assert set(arms)==row['texts'].keys()
        for a in arms:
            text=row['texts'][a]
            assert text
            if text in seen:aliases[i,a]=seen[text]
            else:
                jobs.append((i,a))
                seen[text]=(i,a)
    jobs.sort(key=lambda r:sha(rows[r[0]]['id']+'|'+r[1]+'|42'))
    assert set(aliases.values())<=set(jobs)
    assert len(set(jobs)|set(aliases))==len(rows)*len(arms)
    return [jobs[i:i+4] for i in range(0,len(jobs),4)],aliases
def identity(rows,batch):
    return [(rows[i]['id'],a,rows[i]['sha256'],rows[i]['texts'][a]) for i,a in batch]
def verified(model,stage):
    root=DB/model/stage
    receipt=read(root/'complete.json')
    assert filehash(root/'predictions.sqlite')==receipt['sha256']
    assert filehash(root/'contract.json')==receipt['contract']
    return read(root/'contract.json')
def snap(folder,model):
    frozen=verified(model,'factorial')
    orig=old.rows_for('factorial')
    jobs,aliases=batches(orig)
    assert (jobs,aliases,{})==old.plan_batches('factorial',orig)
    meta=read(folder/'counts.json')
    assert meta['review']==lock() and meta['factorial_hash']==filehash(folder/'factorial.jsonl')
    rows=list(objs(folder/'factorial.jsonl'))
    assert len({r['id'] for r in rows})==len(rows)==meta['rows']['follow_primary_v2']
    assert len(rows)==sum(r['split']=='follow' and r.get('primary2',False) for r in objs(folder/'pairs.jsonl.gz'))
    prior={r['id']:r for r in orig}
    jobs2,aliases2=batches(rows)
    digests=[old.digest(rows,b) for b in jobs2]
    keys1=[old.digest(orig,b) for b in jobs]
    assert len(set(digests))==len(digests)
    source=dict(zip(keys1,range(len(keys1))))
    use={j:source[k] for j,k in enumerate(digests) if k in source}
    for j,v in use.items():
        assert identity(rows,jobs2[j])==identity(orig,jobs[v])
    ids={r['id']:r for r in rows}
    same=lambda i:orig[i]['id'] in ids and orig[i]['texts']==ids[orig[i]['id']]['texts']
    checks=[j for j,b in enumerate(jobs) if all(same(i) for i,a in b) and len(b)==4][:4]
    assert len(checks)==4
    inputs={r['id']:r for r in objs(folder/'pairs.jsonl.gz') if r.get('primary2') and r['split']=='follow'}
    counter=[]
    replay=[]
    unavailable=set()
    for k,r in enumerate(rows):
        c=prior.get(r['id'])
        assert not c or c['sha256']==r['sha256']
        raw=inputs[r['id']]
        texts={a:join(t) for a,t in cross(raw['v1']).items()}
        assert c is None or texts==c['texts']
        counter.append({**r,'texts':texts})
        local=raw.get('linux_T0',raw['v1']['T'])
        if local is None:
            unavailable.add(r['id'])
            replay.append(None)
        else:
            replay.append({**r,'texts':{a:join(t) for a,t in cross(dict(raw['v1'],T=local)).items()}})
    # Counterfactual on the SAME four slots for any actually modified input.
    # A merge can hide a different old string at the same slot. Rotate all
    # distinct old strings there while preserving the four-row grouping.
    want={}
    for table in [counter,replay]:
        for i,r in enumerate(rows):
            if table[i] is None:continue
            for a in FIVE:
                slot=aliases2.get((i,a),(i,a))
                value=table[i]['texts'][a]
                if value!=r['texts'][a] and value not in want.setdefault(slot,[]):
                    want[slot].append(value)
    tasks={}
    before_ref={}
    for j in range(max(map(len,want.values()),default=0)):
        var=[dict(r,texts=r['texts'].copy()) for r in rows]
        name='same_slots' if j==0 else f'merged_{j}'
        for (i,a),values in want.items():
            if j<len(values):var[i]['texts'][a]=values[j]
        groups=[n for n,b in enumerate(jobs2) if old.digest(var,b)!=digests[n]]
        tasks[name]=(var,groups)
    linux_ref={}
    for table,refs in [(counter,before_ref),(replay,linux_ref)]:
        for i,r in enumerate(rows):
            if table[i] is None:continue
            for a in FIVE:
                slot=aliases2.get((i,a),(i,a))
                value=table[i]['texts'][a]
                tag='v2' if value==r['texts'][a] else list(tasks)[want[slot].index(value)]
                ref=rows if tag=='v2' else tasks[tag][0]
                assert ref[i]['texts'][slot[1]]==value
                refs[r['id'],a]=(tag,(r['id'],slot[1]))
    extra=[n for _,groups in tasks.values() for n in groups]
    fresh=[j for j,b in enumerate(jobs2) if j not in use]
    plan=dict(model=model,review=meta['review'],manifest=meta['factorial_hash'],experiment='factorial',
              n=len(rows),items=len({keys(k)[0] for k in ids}),controls=checks,
              old_rows=len(orig),common=len(ids.keys()&prior.keys()),aliases=len(aliases2),
              aliases_old=len(aliases),new_ids=len(ids.keys()-prior.keys()),logical=5*len(rows),
              physical=sum(map(len,jobs2)),groups=len(jobs2),reuse_groups=len(use),
              reuse=sum(len(jobs2[j]) for j in use),fresh=sum(len(jobs2[j]) for j in fresh),
              smoke=16,paired_old=sum(len(jobs2[j]) for j in extra),counter_groups=len(extra),
              rescore=sum(r['gold']!=prior[r['id']]['gold'] for r in rows if r['id'] in prior),
              order_sha=sha(pack(digests)),prior_contract=sha(pack(frozen)),
              source_sha=filehash(N/'solver.py'),model_files=filehash(DB/(model+'.files.json')))
    plan['counter_digest']=sha(pack([[name,[(j,old.digest(var,jobs2[j])) for j in indices]] for name,(var,indices) in tasks.items()]))
    plan['counter_schedules']={k:len(v) for k,(w,v) in tasks.items()}
    plan['merge_slots']=sum(len(v)>1 for v in want.values())
    plan['linux_pre_missing']=len(unavailable)
    plan['linux_pre_diff']=sum(before_ref[k]!=v for k,v in linux_ref.items())
    return SimpleNamespace(**locals())
def detail(s):
    for j,b in enumerate(s.jobs2):
        yield dict(n=j,digest=s.digests[j],old_batch=s.use.get(j),counter=j in s.extra,
                   slots=[(s.rows[i]['id'],a,sha(s.rows[i]['texts'][a])) for i,a in b])
def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
def previous(model):
    with closing(readonly(DB/model/'factorial/predictions.sqlite')) as db:
        return {n:(k,json.loads(a),r) for n,k,a,r in db.execute('select n,key,answers,run from batches')}
def record(db,task,j,digest,outputs,run):
    with db:db.execute('insert into batches values(?,?,?,?,?)',(task,j,digest,pack(outputs),run))
def validate(db,task,groups,rows,jobs):
    done={n:d for n,d in db.execute('select n,digest from batches where task=?',(task,))}
    assert set(done)==set(groups[:len(done)])
    for n,d in done.items():assert old.digest(rows,jobs[n])==d,'stale cache'
    return len(done)
def init(db):
    db.execute('create table if not exists batches(task text,n integer,digest text,answers text,run text, primary key(task,n))')
def run_part(adapter,s,run,db,task,groups,rows,jobs,limit=None):
    import torch
    cfg=s.frozen['model']
    done=validate(db,task,groups,rows,jobs)
    if done==len(groups):return
    start=time.monotonic()
    prev=0
    subtotal=0
    total=sum(len(jobs[n]) for n in groups)
    offset=sum(len(jobs[n]) for n in groups[:done])
    with (run/'metrics.jsonl').open('a') as h:
        for k,j in enumerate(groups[done:],done):
            t=time.monotonic()
            req=[]
            assert guard(torch)['disk_free_gib']>15
            for i,arm in jobs[j]:
                r=rows[i]
                image=ROOT/r['image']
                assert image.resolve().is_relative_to(ROOT.parent) and filehash(image)==r['sha256']
                req.append(dict(input_id=r['id'],image_paths=[str(image)],question_raw=r['texts'][arm],gold_label=r['gold']))
            ans=adapter.generate_batch(req,cfg['prompt_profile'],s.frozen['generation'],
                                        system_prompt=ENGLISH_FIXED_PROMPT,score_labels=True)
            result=[]
            for v,a in zip(req,ans,strict=True):
                assert v['question_raw'] in a.rendered_prompt and a.prompt_token_count>0
                assert a.output_token_count<=s.frozen['generation']['max_new_tokens']
                result.append(dict(raw=a.raw_output,first=a.label_summary.scored_predicted_label,
                                   prompt_tokens=a.prompt_token_count,output_tokens=a.output_token_count,
                                   prompt_sha256=sha(a.rendered_prompt)))
            record(db,task,j,old.digest(rows,jobs[j]),result,run.name)
            subtotal+=len(req)
            end=time.monotonic()
            speed=subtotal/(end-start)
            state=dict(time=now(),pid=os.getpid(),stage=task,model=s.model,processed=offset+subtotal,total=total,
                       batch=j,sequence=k+1,batches=len(groups),warmup=(k==done),seconds=end-t,rows_per_s=speed,
                       eta_s=round((total-offset-subtotal)/speed),status='RUNNING',**guard(torch))
            print(pack(state),file=h)
            if k%10==0 or end-prev>=60 or k+1==len(groups):
                save(run/'status.json',state)
                h.flush()
            if end-prev>=60 or k+1==len(groups):
                prev=end
                print(pack(state),flush=True)
            if limit and k+1>=limit:break
    if not limit:assert validate(db,task,groups,rows,jobs)==len(groups)
def controls(s,db):
    ref=previous(s.model)
    res=dict(n=0,raw=0,label=0,first=0,prompt=0)
    for j,d,ans in db.execute("select n,digest,answers from batches where task='control' order by n"):
        assert d==ref[j][0]
        for a,b in zip(json.loads(ans),ref[j][1],strict=True):
            res['n']+=1
            for k in ('raw','first'):res[k]+=a[k]==b[k]
            res['label']+=parse_label(a['raw'])==parse_label(b['raw'])
            res['prompt']+=a['prompt_sha256']==b['prompt_sha256']
    assert res['n']==16
    return res
def restore(s,dir):
    src=previous(s.model)
    out={}
    with closing(readonly(dir/'v2.sqlite')) as db:
        ctr=controls(s,db)
        can=all(v==16 for v in ctr.values())
        assert read(dir/'control.json')==ctr
        for task,rows,groups in [('v2',s.rows,s.fresh if can else list(range(len(s.jobs2)))),*((t,*u) for t,u in s.tasks.items())]:
            assert validate(db,task,groups,rows,s.jobs2)==len(groups)
            bucket={}
            for j,d,ans,r in db.execute("select n,digest,answers,run from batches where task=?",(task,)):
                bucket[j]=(d,json.loads(ans),r)
            if task=='v2' and can:
                for j,u in s.use.items():
                    assert j not in bucket
                    bucket[j]=src[u]
            if task=='v2':assert len(bucket)==len(s.jobs2)
            for j,(d,ans,r) in bucket.items():
                group=s.jobs2[j]
                assert d==old.digest(rows,group)
                for (i,a),v in zip(group,ans,strict=True):
                    k=rows[i]['id'],a
                    assert (task,k) not in out
                    out[task,k]=dict(v,label=parse_label(v['raw']),source=r,batch=j)
        for (i,a),(p,b) in s.aliases2.items():
            assert i==p and s.rows[i]['texts'][a]==s.rows[i]['texts'][b]
            k=s.rows[i]['id']
            assert ('v2',(k,a)) not in out
            out['v2',(k,a)]=dict(out['v2',(k,b)],alias=b)
        assert set(s.before_ref.values())<=out.keys()
        assert set(s.linux_ref.values())<=out.keys()
        assert sum(task=='v2' for task,k in out)==s.plan['logical']
    return out
def main():
    a=argparse.ArgumentParser()
    a.add_argument('model',choices=[QW,IV])
    a.add_argument('--run',action='store_true')
    a.add_argument('--partial',action='store_true')
    a.add_argument('--smoke',action='store_true')
    args=a.parse_args()
    assert __debug__ and not (args.partial and args.run)
    folder=X/('partial' if args.partial else 'final')
    s=snap(folder,args.model)
    dest=folder/args.model
    dest.mkdir(exist_ok=True)
    plan=dest/'plan.json'
    if plan.exists() and not args.partial:
        assert read(plan)==s.plan or not (dest/'v2.sqlite').exists()
    save(plan,s.plan)
    writejsonl(dest/'groups.jsonl',detail(s))
    print(now(),s.plan,flush=True)
    if not args.run:return
    run=Path(os.environ['RUN'])
    path=dest/'v2.sqlite'
    if (dest/'complete.json').exists():
        assert read(dest/'complete.json')['sha256']==filehash(path)
        restore(s,dest)
        return
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    assert torch.cuda.device_count()==1
    initial=guard(torch,True)
    assert initial['disk_free_gib']>15
    torch.cuda.set_per_process_memory_fraction(.89,0)
    set_seed(42)
    model=args.model
    cfg=spec(model)
    assert contract(model,'factorial',cfg)==s.frozen,'v1 device/runtime or code differs'
    local=snapshot(model)
    assert all(not digest or filehash(local/k)==digest for k,(n,digest) in read(DB/(model+'.files.json'))['files'].items())
    with closing(sqlite3.connect(path)) as db:
        init(db)
        status=dict(stage='factorial',pid=os.getpid(),start=now(),git=DEV,dirty=True,plan=s.plan,
                    contract=s.frozen,previous_runs=sorted({r for r, in db.execute('select distinct run from batches')}),preflight=initial)
        save(run/'run.json',status)
        adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),dict(cfg,model_id=str(local)))
        run_part(adapter,s,run,db,'control',s.checks,s.orig,s.jobs)
        ctl=controls(s,db)
        print(now(),'unchanged batch replay',ctl,flush=True)
        save(dest/'control.json',ctl)
        if args.smoke:return
        run_part(adapter,s,run,db,'v2',s.fresh if all(v==16 for v in ctl.values()) else list(range(len(s.jobs2))),s.rows,s.jobs2)
        for task,(var,groups) in s.tasks.items():
            run_part(adapter,s,run,db,task,groups,var,s.jobs2)
    ans=restore(s,dest)
    info=dict(status='DONE',time=now(),sha256=filehash(path),plan=filehash(plan),predictions=len(ans),run=run.name,control=ctl)
    save(dest/'complete.json',info)
    save(run/'status.json',info)
    print(now(),info)
if __name__=='__main__':main()

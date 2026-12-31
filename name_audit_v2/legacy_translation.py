"""Replay only direct source-span dependents. All caches here are distinct from historical trials."""
from old_search import *
from topup import lock
from followup_rel_4lang.method_dev.rel_bridge.runner import guard
from mpr_crosslocale.inference.runtime import software_versions,hardware_metadata
import time,fcntl,argparse
import panel_weights as pw
MODEL='qwen3_8b_audit'
REG=read(N/'legacy_lm.json')
pw.REG[MODEL]=REG
TS=ARCH/'two_stage_v2_hybrid'
EX=ARCH/'oracle_span_exact_v1'
BACK=TARGET/'lm'
PREFIX={'oracle_span_selective':'e','TS_SEL_GUI_ORACLE':'s','TS_SEL_TXT_ORACLE':'s'}
def sources():
    return {str(f.relative_to(ROOT)):filehash(f)for f in [N/'LEGACY_KO.md',N/'legacy_lm.json',N/'old_search.py',
      N/'legacy_translation.py',Path(exact.__file__),Path(ts.__file__),Path(pipeline.__file__),M/'two_stage_v2/prompts.py',
      M/'scripts/run_search_trial.py',M/'scripts/backend.py',ROOT/'01_code/src/mpr_crosslocale/methods/selective_alignment/search.py']}
def plans():
    u=universe(True)
    orig,refs,labels=inputs(u)
    docs=[]
    sources_={}
    inventory={}
    specs={}
    def stored(p):
        sources_[str(p.relative_to(ROOT))]=filehash(p)
        return read(p)
    def index(p):
        sources_[str(p.relative_to(ROOT))]=filehash(p)
        return by_id(p)
    for group in COHORTS:
        folder=EX/group
        q=stored(folder/'plan.json')
        assert specs.setdefault('e',q['config'])==q['config']
        fields_=index(folder/'inputs.jsonl')
        annotations=index(folder/'oracle_source_spans.jsonl')
        table=folder/'rewrite/attempt_0001'
        previous=index(table/'rewritten.jsonl')
        inv=stored(folder/'frozen_inventories.json')
        assert digest(list(fields_.values()))==q['inputs_sha256']and digest(inv)==q['inventories_sha256']
        assert digest(list(annotations.values()))==q['canonical_spans_sha256']
        calls=iter(stored(table/'calls.json'))
        for k,row in fields_.items():
            assert orig[k]==row and refs[k][0]==annotations[k]['referents']
            ref=refs[k][0]
            r=previous[k]
            assert r['inventory']==inv[row['image_sha256']] and r['extracted_referents']==ref
            def local(stage,prompt,payload):
                c=next(calls)
                assert c['prompt_sha256']==digest(prompt)and c['payload_sha256']==digest(payload)
                assert c['stage']==stage=='translate' and c['raw_output']==r['details']['raw_output']
                return c['raw_output']
            check=exact.rewrite(row,'GUI_EXACT',local,ref,r['inventory'])
            assert check['edits']==r['edits'] and r['generation_status']==check['status']
            assert render(check['output'])==r['modified_question']
            docs.append([k,group,ORACLE[0],r['modified_question'],[r['details']['raw_output']] if ref else []])
            inventory[k,'e']=r['inventory']
        assert next(calls,None) is None
    folder=TS/'screen'
    specs['s']=stored(TS/'contract.json')['config']
    rows=index(folder/'inputs.jsonl')
    bins={r['image_sha256']:r for r in objs(folder/'inventory/attempt_0001/inventories.jsonl')}
    for arm in ORACLE[1:]:
        for k,z in index(folder/'rewrite/attempt_0001'/(arm+'.jsonl')).items():
            row=rows[k]
            assert row==orig[k]and refs[k][0]==z['extracted_referents']
            inv=bins[row['image_sha256']] if arm==ORACLE[1]else None
            inventory[k,arm]=inv
            frozen=iter(z['attempts'])
            def invoke(stage,role,system,user):
                v=next(frozen)
                assert (stage,role,system,user)==tuple(v[t]for t in ['stage','role','system_prompt','user_prompt'])
                return {**v}
            r=pipeline.selective(row,refs[k][0],invoke,inv)
            assert next(frozen,None)is None and z['modified_question']==render(r['output'])
            assert z['edits']==r['edits'] and z['status']==r['status']
            docs.append([k,'screen',arm,z['modified_question'],[i['raw_output']for i in z['attempts']]])
    spec=specs['e']['models']['translator']
    assert spec==specs['s']['models']['text']
    assert spec['revision']==REG['revision'] and spec['model_id']==REG['model']
    assert str(pw.paths(MODEL)[2])==spec['path']
    jobs=[]
    for arm in ORACLE:
        rows=[r for r in docs if r[2]==arm]
        fixed_set=sorted([k for k,_,_,_,_ in rows if refs[k][0]==refs[k][1]],key=lambda k:sha('historic-audit/'+k))[:8]
        for k,group,a,prior,rsp in rows:
            changed=refs[k][0]!=refs[k][1]
            if not changed and k not in fixed_set:continue
            for n in ([0,1]if changed else [0]):
                task='prior' if n==0 and changed else 'corrected' if n==1 else 'control'
                inv=inventory[k,'e'if a==ORACLE[0]else a]
                jobs.append(dict(id=k,cohort=group,condition=a,task=task,
                          stamp=sha(pack([k,a,task,orig[k],refs[k][n],inv])),request=(orig[k],refs[k][n],inv),
                          previous=prior,raw=rsp))
    contract=dict(review=lock(),source=sources(),archive=sources_,all_records=len(docs),
                  arm_counts={a:dict(Counter(j['task']for j in jobs if j['condition']==a))for a in ORACLE},
                  queue=sha(pack([r['stamp']for r in jobs])),jobs=len(jobs),oracle_kinds=ORACLE)
    assert len(docs)==1944+288*2 and len(jobs)==2*168+24
    return contract,jobs,specs,docs

def prep():
    meta,jobs,_,_=plans()
    TARGET.mkdir(exist_ok=True);TAKE.mkdir(exist_ok=True)
    fixed(TAKE/'name_queue.json',meta)
    writecsv(TAKE/'name_calls.csv',[{k:j[k]for k in ['id','cohort','condition','task','stamp']} for j in jobs])
    print(now(),'reconstructed',meta['all_records'],'text solver',len(jobs),meta['arm_counts'])
def transform(j,editor):
    a=j['condition']
    row,refs,inv=j['request']
    n=len(editor.calls)
    if a==ORACLE[0]:v=exact.rewrite(row,'GUI_EXACT',editor,refs,inv)
    else:v=pipeline.selective(row,refs,editor,inv)
    calls=editor.calls[n:]
    assert not refs or calls
    summary=dict(question=render(v['output']),status=v['status'],
       prompts=[sha(c['rendered_prompt'])for c in calls],tokens=[c['output_tokens']for c in calls],
       raw=[c['raw_output']for c in calls],edits=v['edits'])
    assert all(c['model_id']==REG['model']and c['revision']==REG['revision']and c['execution_mode']=='gpu' for c in calls)
    return summary
def step(args):
    meta,jobs,cfg,_=plans()
    assert read(TAKE/'name_queue.json')==meta
    assert args.run
    run=Path(os.environ['RUN'])
    import torch,gc
    from transformers import set_seed
    assert torch.cuda.device_count()==1
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    torch.cuda.set_per_process_memory_fraction(.87,0)
    state=guard(torch,True)
    assert state['disk_free_gib']>12 and state['headroom_gib']>21
    snapshot,hashes=pw.require(MODEL)
    BACK.mkdir(exist_ok=True,parents=True)
    check=dict(meta=meta,weights=hashes,sw=software_versions(),hw=hardware_metadata(),seed=[cfg[x]['seed']for x in 'es'])
    fixed(BACK/'contract.json',check)
    save(run/'run.json',dict(start=now(),pid=os.getpid(),source=DEV,model=MODEL,dtype='bfloat16',batch=1,
      hardware=check['hw'],software=check['sw'],seed=check['seed'],revision=REG['revision'],dirty=True,
      contract=filehash(BACK/'contract.json'),resumed=sum((BACK/(j['stamp']+'.json')).exists()for j in jobs)))
    tick=time.monotonic();last=tick;prev=None;engine=None;count=0
    with (run/'metrics.jsonl').open('a')as log:
        for i,j in enumerate(jobs):
            dest=BACK/(j['stamp']+'.json')
            if dest.exists():
                val=read(dest)
                assert val['stamp']==j['stamp'] and val['check']==sha(pack(val['data']))
                continue
            stage=PREFIX[j['condition']]
            if stage!=prev:
                del engine
                gc.collect();torch.cuda.empty_cache()
                guard(torch,True);set_seed(cfg[stage]['seed'])
                c=cfg[stage]
                engine=exact.CachedBackend(exact.TransformersBackend(c,ROOT),c,BACK/'cache_exact') if stage=='e'else ts.Backend(c,ROOT,BACK/'cache_two_stage')
                prev=stage
            before=time.monotonic()
            z=transform(j,engine)
            if stage=='s':torch.set_num_threads(1)
            state=guard(torch)
            save(dest,dict(stamp=j['stamp'],check=sha(pack(z)),run=run.name,data=z))
            count+=1
            t=time.monotonic()
            info=dict(time=now(),status='RUNNING',stage='historical_'+stage,model=MODEL,pid=os.getpid(),
                      processed=i+1,total=len(jobs),eta_s=round((len(jobs)-i-1)*(t-tick)/count),
                      tokens=sum(z['tokens']),rows_per_s=count/(t-tick),seconds=t-before,**state)
            print(pack(info),file=log,flush=True)
            if count==1 or i==len(jobs)-1 or t-last>=60 or prev=='e'and i+1<len(jobs)and PREFIX[jobs[i+1]['condition']]!='e':
                last=t;print(pack(info),flush=True);save(run/'status.json',info)
            if args.smoke:return
    result={j['stamp']:filehash(BACK/(j['stamp']+'.json')) for j in jobs}
    save(BACK/'complete.json',dict(status='DONE',run=run.name,contract=filehash(BACK/'contract.json'),records=result))
    save(run/'status.json',dict(time=now(),status='DONE',processed=len(result),total=len(jobs),completed=now()))
def recover():
    meta,jobs,_,docs=plans()
    seal=read(BACK/'complete.json')
    spec=read(BACK/'contract.json')
    assert meta==spec['meta']==read(TAKE/'name_queue.json')and seal['contract']==filehash(BACK/'contract.json')
    assert len(seal['records'])==len(jobs)
    results={}
    for k,g,a,q,_ in docs:
        results[k,a]=dict(v1=q,before=q,after=q)
    trace=[]
    for j in jobs:
        h=j['stamp']
        f=BACK/(h+'.json')
        assert filehash(f)==seal['records'][h]
        r=read(f);z=r['data']
        assert h==r['stamp']and r['check']==sha(pack(z))
        k,a=j['id'],j['condition'];old=j['previous']
        if j['task']!='control':results[k,a]['after'if j['task']=='corrected'else 'before']=z['question']
        trace.append(dict(id=k,arm=a,task=j['task'],digest=h,old_text=sha(old),new_text=sha(z['question']),
                          raw_equal=int(j['raw']==z['raw']),query_equal=int(old==z['question']),status=z['status'],
                          calls=len(z['prompts']),prompts=sha(pack(z['prompts'])),tokens=sum(z['tokens']),result_sha=filehash(f)))
    writecsv(TAKE/'name_calls_final.csv',trace)
    return results
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ['prep','probe','fetch','smoke','run','recover']:parser.add_argument('--'+name,action='store_true')
    a=parser.parse_args()
    if a.prep:prep()
    if a.fetch or a.probe:
        with (X/'fetch.lock').open('a')as h:
            fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB)
            pw.require(MODEL,a.fetch,a.probe)
    if a.run:step(a)
    if a.recover:recover()

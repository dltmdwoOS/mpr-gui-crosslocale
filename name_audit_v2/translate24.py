"""Incremental MLX calls. Reuse actual rows, never rewrite the original job_hash or raw output."""
from revise import *
from topup import MAP,FINAL,JOBS,lock
import ast, shutil, translation, re
EX=Y/'extra241'
def signature(j):return j['key'],tuple(j['inputs'])
def old_contract():
    d=read(N/'translation_receipt.json')
    assert d['verified']['raw']==filehash(X/'mlx_records.jsonl')
    assert d['verified']['input']==filehash(X/'translator_jobs.jsonl')
    return d['verified']['contract']
def plans():
    stamp=lock()
    contract=old_contract()
    prior=translation.cache()
    prev={signature(r['job']):r for r in objs(X/'mlx_records.jsonl')}
    assert all(v['contract']==contract for v in prev.values()) and len(prev)==270
    after={pid(r):r for r in objs(MAP)}
    boundary={pid(r):r for r in objs(Y/'boundary.jsonl')}
    expected={}
    jobs=list(objs(JOBS))
    for k,r in sorted(prior.items()):
        p,q,g=keys(k)
        n=r['inputs']
        b=names(boundary[p],q)
        s=names(after[p],q)
        if s==n:
            assert b==n
            continue
        expected[k]={'before':n,'boundary':b,'after':s}
    assert len(expected)*2==len(jobs)
    assert all(expected[r['key']][r['version']]==r['inputs'] for r in jobs)
    todo={}
    for k,d in expected.items():
        for version in ('before','after','boundary'):
            task=dict(key=k,version=version,inputs=d[version])
            key=signature(task)
            if key in prev or key in todo:continue
            assert version!='boundary','separate middle list must be budgeted explicitly'
            todo[key]=task
    return expected,prev,list(todo.values())
def setup():
    a,b,c=plans()
    EX.mkdir(exist_ok=True)
    if (EX/'mlx_records.jsonl').exists():
        assert c==list(objs(EX/'translator_jobs.jsonl'))
    else:
        writejsonl(EX/'translator_jobs.jsonl',c)
        shutil.copyfile(X/'mlx_files.json',EX/'mlx_files.json')
    assert filehash(EX/'mlx_files.json')==old_contract()['weights']
    info=dict(lock=lock(),original=dict(contract=old_contract(),calls=len(b)),new=len(c),
          reused=sum(signature(j) in b for j in objs(JOBS)),
          required_per_side=len(a),pending_hash=filehash(EX/'translator_jobs.jsonl'),runner=filehash(N/'translation.py'))
    path=OUT/'translation_plan_241.json'
    if path.exists():assert info==read(path)
    else:save(path,info)
    print(now(),{k:v for k,v in info.items() if k!='original'},flush=True)
    return c
def allrows(complete=True):
    req,past,todo=plans()
    current=(list(objs(EX/'mlx_records.jsonl')) if (EX/'mlx_records.jsonl').exists() else [])
    expected=sorted(todo,key=lambda t:(t['key'],t['version']=='after'))
    assert [r['job'] for r in current]==expected[:len(current)]
    if complete:assert len(current)==len(expected)
    cfg=old_contract()
    new_cfg=dict(cfg,job_hash=filehash(EX/'translator_jobs.jsonl'))
    for row in current:
        assert row['contract']==new_cfg
        s=signature(row['job'])
        assert s not in past
        past[s]=row
    return {k:{v:past.get((k,tuple(x))) for v,x in calls.items()}for k,calls in req.items()}
def validate_prefixes(rows, final_run, root=X):
    """A previous worker may have been interrupted after writing a valid prefix.
    A sealed, zero-exit successor is required. Never rewrite the interrupted log."""
    from itertools import groupby
    assert final_run==Path(final_run).name and final_run
    assert (root/final_run/'exit_code').read_text().strip()=='0'
    offset=0
    trace={}
    for run,parts in groupby(rows,key=lambda z:z['run']):
        group=list(parts)
        assert run and Path(run).name==run and run not in trace
        path=root/run
        runinfo=read(path/'run.json')
        assert runinfo['resume']==offset
        assert all(all(runinfo[key]==val for key,val in x['contract'].items())for x in group)
        code=(path/'exit_code').read_text().strip() if (path/'exit_code').exists()else 'interrupted'
        metrics=[]
        with (path/'metrics.jsonl').open()as fh:
            for line in fh:
                if not line.endswith('\n'):
                    assert code!='0'
                    break
                metrics.append(json.loads(line))
        assert len(group)-int(code!='0')<=len(metrics)<=len(group)
        for n,(r,j)in enumerate(zip(metrics,group),offset+1):
            assert r['completed']==n and r['count']==len(rows)
            assert r['version']==j['job']['version']and r['valid']==(j['translations']is not None)
        trace[run]=dict(resume=offset,records=len(group),metrics=len(metrics),exit=code)
        offset+=len(group)
    return trace
def check():
    from transformers import AutoTokenizer
    rows=allrows()
    c=old_contract()
    src=archive('expA_translation_heldout_20261125/translate_llm.py')
    assert src==(EX/'pinned/translate_llm.py').read_bytes()
    data={v.targets[0].id:ast.literal_eval(v.value) for v in ast.parse(src).body if isinstance(v,ast.Assign) and v.targets[0].id in ['INSTRUCTION','NAMES','REVISION']}
    base=Path(os.environ['HF_HUB_CACHE'])/('models--'+c['model'].replace('/','--'))/'snapshots'/c['revision']
    assert data['REVISION']==c['revision'] and sha(data['INSTRUCTION'])==c['prompt_sha']
    for f,h in read(EX/'mlx_files.json').items():assert filehash(base/f)==h
    tok=AutoTokenizer.from_pretrained(base,local_files_only=True)
    prev=translation.cache()
    check=Counter()
    report=[]
    runs=Counter()
    seen=set()
    for k,d in rows.items():
        p,l,g=keys(k)
        orig=prev[k]
        assert d['before']['job']['inputs']==orig['inputs']
        for r in d.values():
            assert r['job']['key']==k
            key=signature(r['job'])
            if key in seen:continue
            seen.add(key)
            runs[r['run']]+=1
            x=r['job']['inputs']
            user=data['INSTRUCTION'].format(src=data['NAMES'][l],tgt=data['NAMES'][g],n=len(x),items=json.dumps(x,ensure_ascii=False))
            h=sha(tok.apply_chat_template([dict(role='user',content=user)],add_generation_prompt=True,tokenize=False))
            assert h==r['prompt_sha']
            check['prompt']+=1
            m=re.search(r'\[.*\]',r['raw_output'],re.S)
            try:parsed=json.loads(m[0]) if m else None
            except ValueError:parsed=None
            if not isinstance(parsed,list) or len(parsed)!=len(x) or not all(isinstance(z,str)for z in parsed):parsed=None
            assert ([u.strip() for u in parsed] if parsed else None)==r['translations']
        a,b=d['before'],d['after']
        if a['translations'] and orig['translations']:
            for u,v in zip(a['translations'],orig['translations'],strict=True):
                check['name_uses']+=1
                check['same_name_uses']+=u==v
        rec=dict(pair_id=k,before=a['prompt_sha'],after=b['prompt_sha'],old_digest=sha(orig['raw_output']),
            pre_digest=sha(a['raw_output']),post_digest=sha(b['raw_output']),old_list_match=orig['translations']==a['translations'],
            old_raw_match=orig['raw_output']==a['raw_output'],pre_parsed=a['translations'] is not None,
            post_parsed=b['translations'] is not None,pre_run=a['run'],post_run=b['run'])
        for v in ['old_list_match','old_raw_match','pre_parsed','post_parsed']:check[v]+=rec[v]
        report.append(rec)
    bridge=read(EX/'main_complete.json')
    assert bridge['records']==filehash(EX/'mlx_records.jsonl')and bridge['lock']==lock()
    prefixes=validate_prefixes(list(objs(EX/'mlx_records.jsonl')),bridge['run'])
    past=Counter(r['run']for r in objs(X/'mlx_records.jsonl'))
    assert sorted(past)==read(N/'translation_receipt.json')['runs']
    for run,n in runs.items():
        if run in past:
            assert (X/run/'exit_code').read_text().strip()=='0' and n<=past[run]
        else:assert prefixes[run]['records']==n
    writecsv(OUT/'translation_check.csv',report)
    save(OUT/'translation_receipt.json',dict(plan=read(OUT/'translation_plan_241.json'),calls=len(seen),runs=runs,check=check,prefixes=prefixes,
        records=filehash(EX/'mlx_records.jsonl'),prior_records=filehash(X/'mlx_records.jsonl'),review=lock()))
    print(now(),check,runs)
if __name__=='__main__':
    tasks=setup()
    if '--run' in sys.argv:
        translation.X=EX
        translation.diff=lambda:tasks
        translation.run()
        # If a crash followed the last primary generation, subsequent execution
        # still verifies the entire ordered payload before auxiliary work.
        allrows()
        save(EX/'main_complete.json',dict(run=Path(os.environ['RUN']).name,lock=lock(),records=filehash(EX/'mlx_records.jsonl')))
        # A separately archived sensitivity pass. Replace the process to release
        # all MLX allocations before loading the (same) model for singleton jobs.
        os.execv(sys.executable,[sys.executable,'-Bu',str(N/'retry24.py'),'--run'])
    elif '--check' in sys.argv:check()

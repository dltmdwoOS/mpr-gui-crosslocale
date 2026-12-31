"""Reconstruct all first-call inventories, never retry a failed translation or edit a raw response."""
from base import *
import sys, time, platform, fcntl,shutil
from collections import Counter
FOUR='method_6lang_20261119/repo/followup_rel_4lang/artifacts/new_models_expA_20261115/translation/work/'
EXP='expA_translation_6lang_20261115/work/'
def names(m,l):return list(dict.fromkeys(s['text'] for f in F for s in m['spans'][l][f]))
def cache():
    records={}
    for source in [FOUR,EXP,FOLLOW]:
        meta=json.loads(archive(source+'translations_gemma_meta.json'))
        assert sha(pack({k:v for k,v in meta.items() if k!='platform'}))=='a39b5f3eaaddd4fe6eecdda8df6d5f2c99664e318b606d772e7956dc84f9beb1'
        for r in lines(source+'translations_gemma.jsonl'+('.gz' if source==FOLLOW else '')):
            k='::'.join([pid(r),r['src_lang'],r['tgt_lang']])
            if k in records:
                assert source==FOLLOW and records[k]['inputs']==r['inputs']  # pilot was reused in the follow-up
            records[k]=r
    return records
def diff():
    m1={pid(r):r for r in origin()}
    m2={pid(r):r for r in objs(X/'mappings_v2.jsonl')}
    records=cache()
    jobs=[]
    changed=[]
    for k,r in sorted(records.items()):
        p,l,t=keys(k)
        v1=names(m1[p],l)
        v2=names(m2[p],l)
        assert v1==r['inputs']
        if v1!=v2:
            changed.append((k,v1,v2))
    for v in ('before','after'):
        for k,a,b in changed:
            jobs.append(dict(key=k,version=v,inputs=a if v=='before' else b))
    assert len(changed)==len({k for k,a,b in changed}) and len(changed)>=25
    writejsonl(X/'translator_jobs.jsonl',jobs)
    print(now(),'first calls',len(records),'changed',len(changed),flush=True)
    return jobs
def memory():
    c=Path('/sys/fs/cgroup')
    stat=dict(line.split() for line in (c/'memory.stat').read_text().splitlines())
    free=(int((c/'memory.max').read_text())-int((c/'memory.current').read_text())+int(stat['inactive_file']))/2**30
    disk=shutil.disk_usage(X).free/2**30
    assert disk>15 and free>5,(free,disk)
    result=dict(ram_headroom=round(free,1),disk_free=round(disk,1))
    if os.environ.get('MLX_CUDA'):
        import mlx.core as mx
        info=mx.device_info()
        assert 'gpu' in str(mx.default_device()) and info['free_memory']>5*2**30
        result.update(vram_free=round(info['free_memory']/2**30,2),peak_mlx=round(mx.get_peak_memory()/2**30,2))
    return result
def run():
    lock=(X/'mlx.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    run=Path(os.environ['RUN'])
    tasks=diff()
    control=cache()
    order=sorted(tasks,key=lambda t:(t['key'],t['version']=='after'))
    path=X/'mlx_records.jsonl'
    done=list(objs(path)) if path.exists() else []
    assert all(r['job']==order[j] for j,r in enumerate(done))
    if len(done)==len(tasks):return
    (X/'pinned').mkdir(exist_ok=True)
    (X/'pinned/translate_llm.py').write_bytes(archive('expA_translation_heldout_20261125/translate_llm.py'))
    sys.path.insert(0,str(X/'pinned'))
    import translate_llm as tl
    import mlx.core as mx
    from transformers import __version__ as tv
    assert tl.mlx_lm.__version__=='0.32.2'
    target=Path(os.environ['HF_HUB_CACHE'])/'models--mlx-community--gemma-3-12b-it-4bit/snapshots'/tl.REVISION
    assert all((target/k).is_file() for k in read(X/'mlx_files.json'))
    base=dict(mlx=mx.__version__,mlx_lm=tl.mlx_lm.__version__,transformers=tv,model=tl.MODEL_ID,revision=tl.REVISION,
              device=str(mx.default_device()),platform=platform.system()+'-'+platform.machine(),prompt_sha=sha(tl.INSTRUCTION),
              decoding='greedy',max_tokens=512,job_hash=filehash(X/'translator_jobs.jsonl'),weights=filehash(X/'mlx_files.json'))
    save(run/'run.json',dict(**base,time=now(),pid=os.getpid(),resume=len(done),git=DEV))
    assert all(r['contract']==base for r in done)
    assert memory()['ram_headroom']>17
    print(now(),'preflight',memory(),flush=True)
    if os.environ.get('MLX_CUDA'):
        assert memory()['vram_free']>28
        mx.set_memory_limit(30*2**30)
        mx.set_cache_limit(2*2**30)
    model,tok=tl.load(str(target))
    sampler=tl.make_sampler(temp=0.0)
    start=time.monotonic()
    with path.open('a') as out,(run/'metrics.jsonl').open('a') as metrics:
        for j,job in enumerate(order[len(done):],len(done)+1):
            before=time.monotonic()
            p,s,t=keys(job['key'])
            a=job['inputs']
            user=tl.INSTRUCTION.format(src=tl.NAMES[s],tgt=tl.NAMES[t],n=len(a),items=json.dumps(a,ensure_ascii=False))
            prompt=tok.apply_chat_template([{'role':'user','content':user}],add_generation_prompt=True,tokenize=False)
            raw=tl.generate(model,tok,prompt=prompt,max_tokens=512,sampler=sampler,verbose=False)
            parsed=tl.parse_list(raw,len(a))
            rec=dict(job=job,contract=base,prompt_sha=sha(prompt),raw_output=raw,translations=parsed,run=run.name)
            print(pack(rec),file=out,flush=True)
            same=None if job['version']=='after' else parsed==control[job['key']]['translations']
            end=time.monotonic()
            state=dict(time=now(),pid=os.getpid(),completed=j,count=len(order),seconds=end-before,eta_s=(end-start)*(len(order)-j)/(j-len(done)),
                       version=job['version'],replay_match=same,valid=parsed is not None,**memory())
            print(pack(state),flush=True)
            print(pack(state),file=metrics,flush=True)
            save(run/'status.json',state)
if __name__=='__main__':
    if '--run' in sys.argv:run()
    else:diff()

"""Fresh, paired B200 evaluation. Always use start.sh to enter GPU execution."""
from panel_replay import *
from panel_weights import require,REG
from audit_runtime import guard
from mpr_crosslocale.inference.runtime import hardware_metadata,software_versions
import argparse, time, re
from types import SimpleNamespace
from shutil import disk_usage

def config(z,limit,budget):
    assert 0<limit<=16 and 256<=budget<=3072
    p=z.plan
    model=p['model_spec']
    assert model['model_id']==REG[z.m]['model'] and model['revision']==REG[z.m]['revision']
    assert model['dtype']=='bfloat16' and model['generation']['max_new_tokens']==2 and not model['generation']['do_sample']
    files=['models.json','panel.py','panel_replay.py','panel_schedule.py','panel_weights.py','audit_runtime.py','prefix_panel.py','PANEL_KO.md']
    native=ROOT/'01_code/src/mpr_crosslocale'
    files0=['inference/answer_parser.py','inference/label_scoring.py','inference/prompts.py','inference/system_prompts.py',
             'inference/run_cross_locale.py','models/qwen25vl.py','models/qwen3_memory.py','models/internvl25.py','models/minicpmv45.py']
    assert sum(len(g['slots'])for g in z.groups)==len(z.table)
    return dict(checkpoint=model,seed=42,system=p['system'],hardware_limit='1xMIG',upper_batch=limit,
                suffix_token_budget=budget,layout=filehash(z.index/'schedule.json'),slots=p['requests_sha'],
                batches=z.meta['ordered_sha'],probe=z.meta['probe_n'],alias=p['aliases_sha'],replay=p['linux_sha'],
                native_batches=[b['digest']for b in z.direct],review=p['review'],first_key='label',secondary='first',
                source={**{v:filehash(N/v)for v in files},**{v:filehash(native/v)for v in files0}},
                version='causal_image_prefix_v1',pooling='identical_image_bytes_and_final_question')
def log(s):print(now(),s,flush=True)
def go(args,ready=None):
    if ready is not None:z=ready
    elif args.reviewed:
        from plan24 import OUT,TARGET as target
        z=prepare(args.model,target,OUT)
    else:z=prepare(args.model)
    folder=z.target/z.m/args.edition
    cfg=z.plan['model_spec']
    plan=config(z,args.limit,args.budget)
    state=dict(model=z.m,model_rev=cfg['revision'],plan=sha(pack(plan)),edition=args.edition,
             probe=z.meta['probe_n'],paired=len(z.table),native=sum(len(v['slots'])for v in z.direct))
    log(state)
    if not args.run:return
    run=Path(os.environ['RUN'])
    folder.mkdir(exist_ok=True)
    if (folder/'complete.json').exists():
        unpack(z,folder)
        log('All recorded outcomes revalidated, no call')
        return
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    import prefix_panel as pp
    assert torch.cuda.device_count()==1
    initial=guard(torch,True)
    assert initial['disk_free_gib']>15
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    torch.cuda.set_per_process_memory_fraction(.88,0)
    set_seed(42)
    start=now()
    path,sums=require(z.m)
    receipt=dict(**plan,weights=sums,git=DEV,hardware=hardware_metadata(),software=software_versions(),device='cuda:0')
    if not (folder/'contract.json').exists():save(folder/'contract.json',receipt)
    assert receipt==read(folder/'contract.json'),'Changed panel contract, use a new edition'
    digest=filehash(folder/'contract.json')
    dbfile=folder/'predictions.sqlite'
    with closing(sqlite3.connect(dbfile,timeout=60)) as db:
        init(db,digest)
        prev=sorted(r for r, in db.execute('select distinct run from units'))
        save(run/'run.json',dict(**state,contract=receipt,identity=digest,start=start,pid=os.getpid(),dirty=True,previous=prev,initial=initial))
        save(run/'status.json',dict(**state,time=now(),status='LOADING',pid=os.getpid()))
        # The legacy tokenizer explicitly calls hf_hub_download using a repo ID.
        # Offline mode and the pinned revision are mandatory for these adapters.
        assert os.environ['HF_HUB_OFFLINE']=='1' and os.environ['TRANSFORMERS_OFFLINE']=='1'
        local=cfg if cfg['model_family'] in ('minicpmv','internvl2_5') else dict(cfg,model_id=str(path))
        adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),local)
        assert not adapter.model.training
        log(guard(torch))
        checked=set()
        def part(stage,end,label):
            work=z.direct if stage=='native' else z.groups
            done=validate(db,stage,work)
            if done>=end:return
            warm=time.monotonic()
            last=0
            processed=sum(len(t['slots'])for t in work[:done])
            baseline=processed
            total=sum(len(t['slots'])for t in work[:end])
            with (run/'metrics.jsonl').open('a') as f:
                for j in range(done,end):
                    tick=time.monotonic()
                    assert guard(torch)['disk_free_gib']>=15
                    job=work[j]
                    indices=job['slots']
                    rows=[z.table[v]for v in indices]
                    for r in rows:
                        image=RAW/'images'/r[3]
                        ident=(r[1],image)
                        if ident not in checked:
                            assert image.resolve().is_relative_to(ROOT.parent) and filehash(image)==r[1]
                            checked.add(ident)
                    if stage=='native':
                        outputs={'rows':pp.native(adapter,rows,cfg,job['inspect'])}
                    else:
                        outputs=pp.shared(adapter,rows,cfg,args.limit,args.budget,job['checks'])
                    for k,r in zip(indices,outputs['rows'],strict=True):
                        assert k not in z.prompts or r['prompt']==z.prompts[k],(k,'archived rendering mismatch')
                    record(db,stage,job,outputs,run.name)
                    processed+=len(indices)
                    elapsed=time.monotonic()
                    speed=(processed-baseline)/(elapsed-warm)
                    data=dict(time=now(),pid=os.getpid(),stage=label,model=z.m,status='RUNNING',processed=processed,
                            total=total,batch=j+1,batches=end,rows_per_s=round(speed,4),seconds=elapsed-tick,
                            rows=len(rows),eta_s=round((total-processed)/speed),warmup=j==done,
                            prefix_length=outputs.get('prefix'),decoding_batches=len(outputs.get('parts',[1])),
                            max_prompt=max(v['length']for v in outputs['rows']),**guard(torch))
                    print(pack(data),file=f)
                    if j%8==0 or elapsed-last>=60 or j+1==end:
                        f.flush()
                        save(run/'status.json',data)
                    if elapsed-last>=60 or j+1==end:
                        last=elapsed
                        log(pack(data))
        part('native',len(z.direct),'old_controls_and_native')
        # Preserve all controls and the unmodified outcomes even if the quality gate fails.
        part('paired',z.meta['probe_groups'],'image_prefix_validation')
        gate=calibration(db,z)
        save(folder/'probe.json',gate)
        log(gate)
        if not gate['pass_gate']:raise RuntimeError('Native equivalence probe failed, retained evidence')
        if args.probe:
            save(run/'status.json',dict(status='PROBE_COMPLETE',time=now(),**state))
            return
        part('paired',len(z.groups),'paired_full')
    records=unpack(z,folder,False)
    assert set(records)==set(range(len(z.table)))
    info=dict(status='DONE',time=now(),run=run.name,model=z.m,n=len(records),contract_sha=digest,
              sha=filehash(dbfile),gate=gate,unparsed=sum(z['label'] is None for z in records.values()))
    save(folder/'complete.json',info)
    save(run/'status.json',info)
    log(info)
def main():
    p=argparse.ArgumentParser()
    p.add_argument('model',choices=MODELS)
    p.add_argument('--run',action='store_true')
    p.add_argument('--probe',action='store_true')
    p.add_argument('--reviewed',action='store_true')
    p.add_argument('--limit',type=int,default=10)
    p.add_argument('--budget',type=int,default=1792)
    p.add_argument('--edition',default='p01')
    args=p.parse_args()
    assert re.fullmatch(r'p[0-9]{2}',args.edition)
    try:go(args)
    except BaseException as e:
        if args.run and os.environ.get('RUN'):
            run=Path(os.environ['RUN'])
            status=read(run/'status.json') if (run/'status.json').exists() else {}
            save(run/'status.json',dict(status,time=now(),status='FAILED',error=type(e).__name__))
        raise
if __name__=='__main__':main()

"""One GPU model at a time. Durable results are keyed by stage, input and batch."""
from contextlib import closing
import hashlib
import json
import os
import resource
import sqlite3
import time
from types import SimpleNamespace
from pathlib import Path

from followup_rel_4lang.grounding_eval import run_qwen3_prompt_pilot as pilot
from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT
from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
from .models import BASE, ROOT, OLD, WORK, IV, QW, GIB, now, sha, spec, memory, log, read, save, snapshot
from .protocol import ORDER, TEMPLATES, protocol, selected, render
from .queue import digest, pilot_check, plan_batches, reassemble, rows_for

LIMITS = {'do_sample':False, 'num_beams':1, 'max_new_tokens':64}


def guard(torch, loading=False):
    state=memory()
    free,capacity=torch.cuda.mem_get_info(0)
    cached=torch.cuda.memory_reserved(0)-torch.cuda.memory_allocated(0)
    state.update(vram_free_gib=round(free/GIB,3), vram_capacity_gib=round(capacity/GIB,3),
                 peak_reserved_gib=round(torch.cuda.max_memory_reserved()/GIB,3),
                 rss_peak_gib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20,3))
    if (state['disk_free_gib'] < 5 or state['headroom_gib'] < (17 if loading else 5)
        or free < 3*GIB or free+cached < (34 if loading else 6)*GIB):
        raise RuntimeError('Resource guard stopped the worker: ' + str(state))
    return state


def contract(model,stage,config):
    old=read(OLD/model/'contract.json')
    hw,sw=hardware_metadata(),software_versions()
    assert old['software']==sw and old['hardware']==hw and old['model']==config
    assert old['seed']==42 and old['batch_size']==4
    coords=stage in (*ORDER,'ground')
    sources=[BASE/n for n in ('models.py','prepare.py','queue.py','runner.py','protocol.py')]
    sources += [Path(pilot.__file__),ROOT/'followup_rel_4lang/grounding_eval/point_format.py']
    src=ROOT/'01_code/src/mpr_crosslocale'
    sources += [src/p for p in ('inference/answer_parser.py','inference/prompts.py','inference/system_prompts.py',
                                  'inference/run_cross_locale.py','models/internvl25.py','models/qwen25vl.py')]
    return dict(software=sw,hardware=hw,model=config,seed=42,batch=4,stage=stage,
                input_sha256=read(WORK/'plan.json')['stage_hashes']['pilot' if stage in ORDER else stage],
                generation=LIMITS if coords else config['generation'],
                system='checkpoint_default' if coords else ENGLISH_FIXED_PROMPT,
                coordinate_rule=protocol(stage) if coords else None,
                prompt=TEMPLATES[protocol(stage)] if coords else config['prompt_profile'],
                source={str(p.relative_to(ROOT)):sha(p) for p in sources})


def run_stage(model,stage,adapter,config,run):
    import torch
    work=WORK/model/stage
    work.mkdir(parents=True,exist_ok=True)
    frozen=contract(model,stage,config)
    lock=work/'contract.json'
    if not lock.exists():
        save(lock,frozen)
    assert read(lock)==frozen, 'Contract changed'
    coords=stage in (*ORDER,'ground')
    rows=rows_for(stage)
    jobs,_,_=plan_batches(stage,rows)
    count=sum(map(len,jobs))
    verified=set()
    with closing(sqlite3.connect(work/'predictions.sqlite',timeout=45)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS batches(n INTEGER PRIMARY KEY, key TEXT UNIQUE, answers TEXT, run TEXT)')
        done={n:k for n,k in db.execute('SELECT n,key FROM batches')}
        assert set(done)==set(range(len(done))) and len(done)<=len(jobs)
        for n,k in done.items():
            assert k==digest(rows,jobs[n])
        total=sum(map(len,jobs[:len(done)]))
        log(model,stage,'resume',total,'/',count,'batches',len(done),'/',len(jobs))
        fresh=0
        start=time.monotonic()
        report=start
        with (run/'metrics.jsonl').open('a') as metrics:
            for n in range(len(done),len(jobs)):
                tick=time.monotonic()
                batch=jobs[n]
                guard(torch)
                request=[]
                for i,arm in batch:
                    row=rows[i]
                    path=ROOT/row['image']
                    if (path,row['sha256']) not in verified:
                        assert path.resolve().is_relative_to(ROOT) and sha(path)==row['sha256']
                        verified.add((path,row['sha256']))
                    text=row['texts'][arm]
                    request.append(dict(input_id=row['id'],image_paths=[str(path)],
                                        question_raw=render(stage,text) if coords else text))
                    if not coords:
                        # Only used by the optional first-logit scorer after generation.
                        request[-1]['gold_label']=row['gold']
                result=adapter.generate_batch(request,'mpr_minimal_v1' if coords else config['prompt_profile'],
                                              frozen['generation'],system_prompt=None if coords else ENGLISH_FIXED_PROMPT,
                                              score_labels=not coords)
                assert len(result)==len(batch)
                rec=[]
                for r,out in zip(request,result,strict=True):
                    assert r['question_raw'] in out.rendered_prompt
                    assert out.prompt_token_count>0 and out.output_token_count<=frozen['generation']['max_new_tokens']
                    rec.append(dict(raw=out.raw_output,first=None if coords else out.label_summary.scored_predicted_label,
                                    prompt_tokens=out.prompt_token_count,output_tokens=out.output_token_count,
                                    prompt_sha256=hashlib.sha256(out.rendered_prompt.encode()).hexdigest()))
                with db:
                    db.execute('INSERT INTO batches VALUES (?,?,?,?)',
                               (n,digest(rows,batch),json.dumps(rec,ensure_ascii=False),run.name))
                fresh+=len(batch)
                total+=len(batch)
                end=time.monotonic()
                rate=fresh/(end-start)
                state=dict(time=now(),worker=os.getpid(),model=model,stage=stage,batch=n+1,batches=len(jobs),
                           processed=total,total=count,rows_per_s=round(rate,3),seconds=round(end-tick,4),
                           eta_seconds=round((count-total)/rate),**guard(torch))
                print(json.dumps(state),file=metrics)
                if not n%10 or n==len(done) or end-report>=60 or total==count:
                    metrics.flush()
                    save(run/'progress.json',state)
                if n==len(done) or end-report>=60 or total==count:
                    log(model,stage,total,'/',count,'ETA',state['eta_seconds'],'s','peak',state['peak_reserved_gib'],'GiB')
                    report=end
        assert total==count
    answers=reassemble(stage,rows,work)
    summary=dict(n=len(answers),fresh_plan=count,sha256=sha(work/'predictions.sqlite'),
                 contract=sha(lock),completed=now())
    if stage in ORDER:
        summary.update(pilot_check(answers))
    save(work/'complete.json',summary)
    log('verified',model,stage,summary)
    return summary


def worker(model,run,pilot_only):
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    assert __debug__ and torch.cuda.device_count()==1
    cfg=spec(model)
    stage_list=[*ORDER,'ground','factorial','scope'] if model==IV else ['factorial']
    if pilot_only:
        assert model==IV
        stage_list=list(ORDER)
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    before=guard(torch,True)
    log('preflight',model,before)
    torch.cuda.set_per_process_memory_fraction(.89,0)
    set_seed(42)
    adapter=None
    for stage in stage_list:
        if stage in ORDER[1:] and selected() is not None and selected()!=stage:
            continue
        if stage=='ground' and selected() is None:
            log('Grounding withheld due to pilot format. Continuing independent MCQ work.')
            continue
        output=WORK/model/stage
        receipt=output/'complete.json'
        if receipt.is_file():
            status=read(receipt)
            assert status['sha256']==sha(output/'predictions.sqlite') and status['contract']==sha(output/'contract.json')
            saved=read(output/'contract.json')
            current=contract(model,stage,cfg)
            if stage=='pilot':
                # Initial run before the parser contingency was added. Verify the original receipt
                # and identical inputs, generation, prompt and environment on replay.
                for k in ('source','coordinate_rule'):
                    saved.pop(k,None)
                    current.pop(k,None)
                assert pilot_check(reassemble(stage,rows_for(stage),output))['proceed']==status['proceed']
            assert saved==current
            log(model,stage,'already verified')
            continue
        if adapter is None:
            local=snapshot(model)
            log('loading',cfg['model_id'],cfg['revision'])
            adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),
                                         {**cfg,'model_id':str(local)})
            log('loaded',model,guard(torch))
        run_stage(model,stage,adapter,cfg,run)
        torch.cuda.empty_cache()


if __name__=='__main__':
    import sys
    worker(sys.argv[1],Path(sys.argv[2]),sys.argv[3]=='pilot')

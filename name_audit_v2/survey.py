"""Secondary machine-only visual quality signals. Never write labels to source, never filter by agreement."""
from base import *
from followup_rel_4lang.method_dev.rel_bridge.runner import guard, snapshot, spec, log, SimpleNamespace
from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
from transformers import set_seed
import torch, time,sqlite3
from contextlib import closing
instruction="""Audit the supplied screenshot and question in its original language. Identify all choices defensible from the screenshot. If none or ambiguous use ?. Check if the referenced items are legible, unambiguous and actually in that position. Return only one line: choice letters or ? | clear, ambiguous or absent | short visual evidence in English (12 words max).\n"""
def run():
    d=Path(os.environ['RUN'])
    cfg=spec(QW)
    job=dict(time=now(),pid=os.getpid(),batch=4,model=cfg,task=instruction,source=filehash(X/'sources.jsonl'),
             git=DEV,seed=42,device='cuda:0',max_tokens=32,dirty=True,stage='blind_machine_triage')
    save(d/'run.json',job)
    assert torch.cuda.device_count()==1
    torch.set_num_threads(2)
    torch.cuda.set_per_process_memory_fraction(.89,0)
    log(guard(torch,True))
    set_seed(42)
    rows=list(objs(X/'sources.jsonl'))
    high={k.rsplit('::',2)[0] for k in subset()}
    rows.sort(key=lambda r:(r['id'] not in high, r['i'],L.index(r['l'])))
    path=X/'triage.sqlite'
    with closing(sqlite3.connect(path)) as db, (d/'metrics.jsonl').open('a') as f:
        db.execute('create table if not exists batches(n integer primary key, digest text, answers text, run text)')
        old=dict(db.execute('select n,digest from batches'))
        assert list(sorted(old))==list(range(len(old)))
        start=time.monotonic()
        adapter=None
        last=0
        cfg2={**cfg,'model_id':str(snapshot(QW))}
        for n,s in enumerate(range(0,len(rows),4)):
            batch=rows[s:s+4]
            code=sha(pack([instruction,cfg,batch,job['max_tokens']]))
            if n in old:
                assert old[n]==code
                continue
            if not adapter:
                adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),cfg2)
                start=time.monotonic()
            tick=time.monotonic()
            guard(torch)
            req=[]
            for r in batch:
                p=RAW/'images'/r['asset']
                assert filehash(p)==r['sha']
                req.append(dict(input_id=r['id'],image_paths=[str(p)],question_raw=instruction+join(r['fields'])))
            out=adapter.generate_batch(req,'mpr_minimal_v1',dict(do_sample=False,num_beams=1,max_new_tokens=32),system_prompt=None,score_labels=False)
            result=[(r['i'],r['l'],o.raw_output,sha(o.rendered_prompt)) for r,o in zip(batch,out,strict=True)]
            with db:db.execute('insert into batches values (?,?,?,?)',(n,code,pack(result),d.name))
            end=time.monotonic()
            rate=(s+4-len(old)*4)/(end-start)
            rec=dict(time=now(),pid=os.getpid(),stage='screen',batch=n+1,rows=s+4,total=len(rows),sps=rate,seconds=end-tick,
                     eta_s=round((len(rows)-s-4)/rate),**guard(torch))
            print(pack(rec),file=f)
            if end-last>60 or s+4==len(rows) or n==len(old):
                last=end
                f.flush()
                log(rec)
                save(d/'status.json',rec)
        assert db.execute('select count(*) from batches').fetchone()[0]*4==2196
        save(d/'status.json',dict(time=now(),status='DONE',rows=2196,output=path.name))
if __name__=='__main__':run()

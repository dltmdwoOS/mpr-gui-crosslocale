"""Verify the first-call corpus. The local tokenizer is used only to reproduce the chat template."""
from base import *
from translation import FOUR,EXP,cache,names
from layout import lock
from preflight import mlx
import ast, sys
from collections import Counter

def verify():
    stamp=lock()
    metric=mlx()
    meta=[json.loads(archive(s+'translations_gemma_meta.json'))for s in (FOUR,EXP,FOLLOW)]
    original=archive('expA_translation_heldout_20261125/translate_llm.py')
    assert (X/'pinned/translate_llm.py').read_bytes()==original
    constants={t.targets[0].id:ast.literal_eval(t.value)for t in ast.parse(original).body if isinstance(t,ast.Assign) and t.targets[0].id in ['INSTRUCTION','NAMES','REVISION','MODEL_ID']}
    c=metric['contract']
    assert all(c['model']==m['model_id']==constants['MODEL_ID'] and c['revision']==m['revision']==constants['REVISION'] and c['mlx_lm']==m['mlx_lm'] and c['max_tokens']==m['max_tokens']==512 and c['prompt_sha']==sha(m['instruction'])==sha(constants['INSTRUCTION']) for m in meta)
    assert c['decoding']=='greedy' and all(m['decoding']=='greedy (temp 0)' for m in meta)
    assert c['job_hash']==metric['input'] and c['weights']==filehash(X/'mlx_files.json')
    from transformers import AutoTokenizer
    path=Path(os.environ['HF_HUB_CACHE'])/('models--'+c['model'].replace('/','--'))/'snapshots'/c['revision']
    for f,h in read(X/'mlx_files.json').items():
        assert filehash(path/f)==h,f
    tok=AutoTokenizer.from_pretrained(path,local_files_only=True)
    old=cache()
    orig={pid(r):r for r in origin()}
    fixed={pid(r):r for r in objs(X/'mappings_v2.jsonl')}
    target={k for k in old if names(orig[keys(k)[0]],keys(k)[1])!=names(fixed[keys(k)[0]],keys(k)[1])}
    rows=list(objs(X/'mlx_records.jsonl'))
    assert len(target)*2==len(rows) and set(r['job']['key']for r in rows)==target
    checks=Counter()
    for r in rows:
        j=r['job']
        k=j['key']
        p,l,g=keys(k)
        x=j['inputs']
        assert names((orig if j['version']=='before' else fixed)[p],l)==x
        msg=constants['INSTRUCTION'].format(src=constants['NAMES'][l],tgt=constants['NAMES'][g],n=len(x),items=json.dumps(x,ensure_ascii=False))
        prompt=tok.apply_chat_template([dict(role='user',content=msg)],add_generation_prompt=True,tokenize=False)
        assert sha(prompt)==r['prompt_sha'],k
        checks['prompt']+=1
        checks['failed']+=r['translations'] is None
        if j['version']=='before' and r['translations'] and old[k]['translations']:
            for u,v in zip(r['translations'],old[k]['translations'],strict=True):
                checks['name_uses']+=1
                checks['same_name_uses']+=u==v
    runs={r['run']for r in rows}
    for run in runs:
        d=X/run
        assert (d/'exit_code').read_text().strip()=='0' and read(d/'run.json')['job_hash']==metric['input']
        assert sum(1 for _ in objs(d/'metrics.jsonl'))==sum(r['run']==run for r in rows)
    save(N/'translation_receipt.json',dict(verified=metric,review=stamp,runs=sorted(runs),checks=dict(checks),
         code=sha(original),prior_platform=meta[0]['platform'],first_attempts_only=True))
    print(now(),metric['counts'],dict(checks),flush=True)
if __name__=='__main__':verify()

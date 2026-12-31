"""Reproduce the old untranslated-name sensitivity. Never modifies first pass T."""
from base import *
from translation import FOUR,EXP,cache,names,memory
from revise import Y,OUT
from topup import MAP,FINAL,JOBS,lock
from collections import defaultdict,Counter
import ast,unicodedata,re,sys,time,fcntl
EX=Y/'retry'
PATH=EX/'mlx_singletons.jsonl'
PROMPT_HASH="299d2866fac50f3981d0a7bd08e2c207d0230b8f93c5f3212c3ab2bc31568739"
PROG=EXP.split('work/')[0]+'retry_untranslated.py'
PROMPT=next(ast.literal_eval(x.value)for x in ast.parse(archive(PROG)).body if isinstance(x,ast.Assign) and x.targets[0].id=='PROMPT')
assert sha(PROMPT)==PROMPT_HASH
def untranslated(s,t,g,new):
    if t!=s or sum(ch.isalpha()for ch in s)<=2:return False
    c=Counter()
    letters=('LATIN','CYRILLIC','THAI','CJK')+(('HIRAGANA','KATAKANA')if new else ())
    for ch in s:
        if ch.isalpha():
            n=unicodedata.name(ch,'')
            for key in letters:
                if n.startswith(key) or (key=='CJK' and 'CJK'in n):c[key]+=1
    return bool(c) and c.most_common(1)[0][0] not in dict(en=['LATIN'],fr=['LATIN'],ru=['CYRILLIC'],
                                th=['THAI'],zh=['CJK'],ja=['HIRAGANA','KATAKANA','CJK'])[g]
def parse(text):
    m=re.search(r'\[.*\]',text,re.S)
    if not m:return None
    try:x=json.loads(m[0])
    except ValueError:x=[]
    if isinstance(x,list) and len(x)==1 and isinstance(x[0],str):return x[0].strip()
    if '["' in text and '"]' in text:return text[text.index('["')+2:text.rindex('"]')].strip() or None
def eligible(k,d):
    p,q,g=keys(k)
    return {(k,n) for n,t in d.items()if untranslated(n,t,g,not {q,g}.issubset(L[:4]))}
def apply(k,d,proposed):
    short={x:proposed[k,x] for _,x in eligible(k,d) if proposed.get((k,x))is not None}
    group=Counter()
    group.update({**d,**short}.values())
    return {s:short[s] if s in short and group[short[s]]==1 else d[s] for s in d}
def archive_side():
    from compile24 import rejoin
    proposed={}
    first=defaultdict(dict)
    old=defaultdict(dict)
    labels={}
    expected=set()
    spans=[]
    ms={pid(x):x for x in objs(X/'map1')}
    for i,f in enumerate([FOUR,EXP]):
        for z in lines(f+'translations_gemma_untranslated.jsonl'):
            k='::'.join((pid(z),z['src_lang'],z['tgt_lang']))
            n,=z['inputs']
            assert sha(z['prompt'])==PROMPT_HASH
            val=parse(z['raw_output'])
            assert z['translations']==[val] and (k,n) not in proposed
            proposed[k,n]=val
        for stage,d in [('first',first),('retry',old)]:
            for r in lines(f+'T_gemma_'+stage+'_spans.jsonl.gz'):
                k,s,t=r['pair_id'],r['source_text'],r['translation']
                assert d[k].setdefault(s,t)==t
                assert labels.setdefault(k,r['split'])==r['split']
                if stage=='first' and r['untranslated'] and sum(c.isalpha()for c in s)>2:expected.add((k,s))
        for r in lines(f+'T_gemma_retry_conditions.jsonl'+('.gz'if i else '')):
            k=r['pair_id']
            p,q,g=keys(k)
            assert fields(r)==rejoin(ms[p],q,tr=old[k])
    assert expected==set(proposed)==set().union(*(eligible(k,d) for k,d in first.items()))
    assert len(old)==len(first)==len(labels)==5004 and len(proposed)==451
    assert all(apply(k,d,proposed)==old[k] for k,d in first.items())
    return labels,first,proposed,old
def new_names(partial=False):
    import translate24
    labels,first,proposed,old=archive_side()
    calls=translate24.allrows(not partial)
    model={pid(x):x for x in objs(MAP)}
    after={}
    for k in first:
        new=first[k]
        if k in calls:
            o=calls[k]['after']
            if not o or o['translations'] is None:continue
            new=dict(zip(o['job']['inputs'],o['translations'],strict=True))
        p,q,g=keys(k)
        assert set(names(model[p],q))==set(new)
        after[k]=new
    needs=set().union(*(eligible(k,d)for k,d in after.items()))
    todo=sorted(needs-set(proposed))
    return labels,first,proposed,old,after,needs,todo
def inputs(partial=False):
    from compile24 import rejoin,output
    labels,first,proposed,old,after,needs,todo=new_names(partial)
    extra=list(objs(PATH))if PATH.exists()else []
    assert [(e['id'],e['text'])for e in extra]==todo[:len(extra)]
    for e in extra:
        assert parse(e['raw'])==e['parsed'] and e['instruction_sha']==PROMPT_HASH and e['tokens']==128
        proposed[e['id'],e['text']]=e['parsed']
    if not partial:assert len(todo)==len(extra)
    table={pid(x):x for x in objs(MAP)}
    before={pid(x):x for x in objs(X/'map1')}
    side={}
    cc=Counter()
    for r in objs(output(partial)/'pairs.jsonl.gz'):
        k=r['id']
        if k not in labels:continue
        p,q,g=keys(k)
        assert rejoin(before[p],q,tr=first[k])==r['v1']['T']
        b=rejoin(before[p],q,tr=old[k])
        assert (labels[k]=='main')==(r['split']=='dev')
        if k in after:
            assert rejoin(table[p],q,tr=after[k])==r['v2']['T']
            c=rejoin(table[p],q,tr=apply(k,after[k],proposed))
        else:c=None
        side[k]=(labels[k],b,c)
        unit=labels[k]+'_'
        cc[unit+'old_diff']+=b!=r['v1']['T']
        cc[unit+'new_diff']+=bool(c) and c!=r['v2']['T']
        cc[unit+'corrected']+=bool(c) and b!=c
        cc[unit+'missing']+=not c
    assert len(side)==5004
    if not partial:
        save(OUT/'retry_receipt.json',dict(groups=dict(Counter(labels.values())),retry_calls=451,
                old_reused=len(needs)-len(todo),new=len(todo),counts=cc,
                runs=dict(Counter(e['run']for e in extra)),control=sha(archive(PROG)),prompt=PROMPT_HASH,
                raw_extra=filehash(PATH)if extra else None,review=lock()))
    print(now(),'T_retry',len(needs),len(todo),cc,flush=True)
    return side
def run():
    _,_,_,_,_,needs,todo=new_names()
    EX.mkdir(exist_ok=True)
    plan=dict(order=todo,review=lock(),prompt=PROMPT_HASH,source=sha(archive(PROG)),runner=filehash(N/'retry24.py'))
    layout=EX/'order.json'
    if layout.exists():assert read(layout)==json.loads(pack(plan))
    else:save(layout,plan)
    old=list(objs(PATH))if PATH.exists()else []
    assert [(r['id'],r['text'])for r in old]==todo[:len(old)]
    print(now(),'side translations',len(needs),len(todo),len(old),flush=True)
    if len(old)==len(todo):return
    run=Path(os.environ['RUN'])/'side'
    run.mkdir(exist_ok=True)
    sys.path.insert(0,str(Y/'extra241/pinned'))
    import translate_llm as tl
    import mlx.core as mx
    assert tl.mlx_lm.__version__=='0.32.2'
    assert memory()['ram_headroom']>17 and memory()['vram_free']>28
    target=Path(os.environ['HF_HUB_CACHE'])/'models--mlx-community--gemma-3-12b-it-4bit/snapshots'/tl.REVISION
    mx.set_memory_limit(30*2**30)
    mx.set_cache_limit(2*2**30)
    save(run/'run.json',dict(start=now(),pid=os.getpid(),stage='T_retry',resume=len(old),revision=tl.REVISION,
         orders=filehash(layout),model=tl.MODEL_ID,mlx_lm=tl.mlx_lm.__version__,device=str(mx.default_device()),decoding='greedy',max_tokens=128))
    model,tok=tl.load(str(target))
    sampler=tl.make_sampler(temp=0.0)
    with PATH.open('a')as dst,(run/'metrics.jsonl').open('a')as trace:
        for n,(k,s)in enumerate(todo[len(old):],len(old)+1):
            p,q,g=keys(k)
            tic=time.monotonic()
            user=PROMPT.format(src=tl.NAMES[q],tgt=tl.NAMES[g],items=json.dumps([s],ensure_ascii=False))
            prompt=tok.apply_chat_template([{'role':'user','content':user}],add_generation_prompt=True,tokenize=False)
            raw=tl.generate(model,tok,prompt=prompt,max_tokens=128,sampler=sampler,verbose=False)
            evidence=dict(id=k,text=s,raw=raw,parsed=parse(raw),prompt_sha=sha(prompt),instruction_sha=PROMPT_HASH,
                          tokens=128,run=run.parent.name)
            print(pack(evidence),file=dst,flush=True)
            r=dict(time=now(),processed=n,total=len(todo),seconds=time.monotonic()-tic,**memory())
            print(pack(r),file=trace,flush=True)
            save(run/'status.json',r)
    save(run/'complete.json',dict(time=now(),total=len(todo),result=filehash(PATH)))
if __name__=='__main__':
    if '--run'in sys.argv:run()
    else:inputs('--partial' in sys.argv)

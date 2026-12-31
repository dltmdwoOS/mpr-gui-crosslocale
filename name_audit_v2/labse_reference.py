"""CPU companion for the archived LaBSE word-similarity check, independent of V1 retrieval.
Uses final hidden state CLS (no BERT pooler) on raw strings stripped at either end.
"""
from tables24 import *
from compile24 import maps,universe,rejoin
from build import FOUR,EXP,FOLLOW,nor,tcaches
from correct import render
import translate24,re,sys
MODEL='836121a0533e5664b21c7aacc5d22951f2b8b25b'
STORE=Y/'name_sim'
def standardize(text):
    return re.sub(r'[\s ]+',' ',re.sub(r'''["'“”«»「」『』‘’]''','',nor(text))).rstrip('.。!！?？ ')
def match(v,g):
    return 'exact' if v==g else 'normalized' if standardize(v)==standardize(g) else 'different'
def firstrows():
    for path in [FOUR,EXP,FOLLOW]:
        f='T_gemma_spans.jsonl.gz' if path==FOLLOW else 'T_gemma_first_spans.jsonl.gz'
        sim=None
        if path!=FOLLOW:
            sim=iter(lines(path+('T_gemma_first_similarity.jsonl'if path==FOUR else 'T_gemma_similarity.jsonl')))
        for s in lines(path+f):
            if sim is not None:
                raw=next(sim)
                assert all(s[k]==raw[k]for k in ('pair_id','field','ref_id'))
                s.update(raw)
            assert s['match']==match(s['translation'],s['screen_text']),(s,match(s['translation'],s['screen_text']))
            yield s
        assert not sim or next(sim,None)is None
def translations(early=False):
    maps1,_,_,maps2=maps()
    names0={pid(m):m for m in maps1}
    old=tcaches(names0,False)[0]
    # tcaches returns the historical bare string dictionary keyed by pair.
    after=dict(old)
    if not early:
        for k,calls in translate24.allrows().items():
            r=calls['after']
            after[k]=dict(zip(r['job']['inputs'],r['translations'],strict=True))if r['translations']is not None else None
    return maps1,maps2,old,after

def path():
    return Path(os.environ['HF_HUB_CACHE'])/'models--sentence-transformers--LaBSE/snapshots'/MODEL

def vect(texts):
    # No GPU. Verified against both original, four-decimal similarity archives.
    import torch
    from safetensors.torch import load_file
    from transformers import BertModel,BertTokenizerFast
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    d=path()
    t=BertTokenizerFast(tokenizer_file=str(d/'tokenizer.json'),do_lower_case=False)
    bert=BertModel.from_pretrained(d,local_files_only=True,use_safetensors=True).eval()
    den=load_file(d/'2_Dense/model.safetensors')
    texts=sorted(texts,key=lambda a:(-len(a),a))
    with torch.inference_mode():
        for j in range(0,len(texts),64):
            group=texts[j:j+64]
            tk=t([s.strip()for s in group],padding=True,return_tensors='pt',truncation=True,max_length=256)
            src=bert(**tk).last_hidden_state[:,0]
            vectors=torch.nn.functional.normalize(torch.tanh(
                torch.nn.functional.linear(src,den['linear.weight'],den['linear.bias']))).numpy()
            yield from zip(group,vectors,strict=True)
            if j%2048==0:print(now(),j,len(texts),flush=True)
def texts_of(data):
    return {v for r in data for v in (r['translation'],r['screen_text'],r['source_text'])}
def prepare(early=False):
    STORE.mkdir(exist_ok=True)
    data=list(firstrows())
    choose=texts_of(data)
    for m in maps()[-1]:
        for spans in m['spans'].values():
            if spans:choose.update(s['text']for f in F for s in spans[f])
    if not early:
        for calls in translate24.allrows().values():
            for result in calls.values():
                if result:choose.update(result['translations']or [])
    dest=STORE/('initial.npz'if early else 'full.npz')
    vectors={}
    for source in [STORE/'initial.npz',dest]:
        if source.exists():
            meta=read(source.with_suffix('.json'))
            assert meta['sha']==filehash(source) and meta['code']==filehash(Path(__file__)) and meta['model']==MODEL
            with np.load(source,allow_pickle=False) as arr:vectors.update(zip(arr['text'].tolist(),arr['matrix'],strict=True))
    need=choose-vectors.keys()
    if need:
        vectors.update(vect(need))
        tmp=STORE/'partial.npz'
        np.savez(tmp,text=list(vectors),matrix=np.stack(list(vectors.values())))
        tmp.replace(dest)
        save(dest.with_suffix('.json'),dict(sha=filehash(dest),code=filehash(Path(__file__)),model=MODEL))
    print(now(),'vectors',len(vectors),'new',len(need))
    diffs=[]
    for r in data:
        if 'sim_T_screen'not in r:continue
        g=vectors[r['screen_text']]
        for tag,key in [('translation','sim_T_screen'),('source_text','sim_source_screen')]:
            d=round(float(g@vectors[r[tag]]),4)
            diffs.append([abs(r[key]-d),int((r[key]>=.7)!=(d>=.7))])
    delta=np.array(diffs)
    print('checked',len(delta),'max',delta.max(0),'nonzero',(delta>0).sum(0))
    assert delta[:,0].max()<.00011 and delta[:,1].sum()==0
    save(D/('similarity_calibration'+('_trial'if early else '')+'.json'),dict(model=MODEL,raw_checks=len(delta),rounded_nonzero=int(sum(delta[:,0]>0)),max_abs=float(delta[:,0].max()),threshold_flips=int(delta[:,1].sum())))
    return vectors
if __name__=='__main__':prepare('--trial'in sys.argv)

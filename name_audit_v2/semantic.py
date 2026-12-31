"""Independent multilingual nearest-competitor screen. Scores never decide edits or labels."""
from base import *
import numpy as np
def run():
    import torch
    from safetensors.torch import load_file
    from transformers import BertModel, BertTokenizerFast
    torch.set_num_threads(1)
    d=Path(os.environ['HF_HUB_CACHE'])/'models--sentence-transformers--LaBSE/snapshots/836121a0533e5664b21c7aacc5d22951f2b8b25b'
    tok=BertTokenizerFast(tokenizer_file=str(d/'tokenizer.json'),do_lower_case=False)
    model=BertModel.from_pretrained(d).eval()
    dense=load_file(d/'2_Dense/model.safetensors')
    maps=origin()
    texts=sorted({s['text'] for m in maps for cols in m['spans'].values() if cols for f in F for s in cols[f]}|
                 {v for m in maps for vs in m['fields'].values() for v in vs.values()},key=lambda x:(len(x),x))
    vectors={}
    with torch.no_grad():
        for j in range(0,len(texts),48):
            tt=texts[j:j+48]
            pool=model(**tok(tt,padding=True,return_tensors='pt')).pooler_output
            z=torch.tanh(torch.nn.functional.linear(pool,dense['linear.weight'],dense['linear.bias']))
            vectors.update(zip(tt,torch.nn.functional.normalize(z).numpy()))
    risks=[]
    for i,m in enumerate(maps):
        for mode in ('phrase','field'):
            matrix={l:({s['ref_id']:s['text'] for f in F for s in v[f]} if mode=='phrase' else m['fields'][l])
                    for l,v in m['spans'].items() if v}
            for l,cols in matrix.items():
                for k,s in cols.items():
                    other={t:np.mean([vectors[z]@vectors[vs[t]] for u,vs in matrix.items() if u!=l])
                           for t in cols for z in [s]}
                    b=max(other,key=other.get)
                    h=other[b]-other[k]
                    if h>.07 or other[k]<.37:
                        risks.append(dict(index=i,mode=mode,locale=l,field=k,alternative=b,gap=round(h,4),
                                        score=round(other[k],4),text=s,en=matrix['en'][k]))
    writecsv(X/'semantic.csv',sorted(risks,key=lambda a:-a['gap']))
    print(now(),len(texts),len(risks))
if __name__=='__main__':run()

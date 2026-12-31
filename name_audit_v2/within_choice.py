"""Post-hoc option contrast with common support inside original semantic items.

Never reads new solver labels or changes an admission decision. Runs from the
standalone audit bundle without ignored files or upstream model repositories.
"""
import argparse
from collections import defaultdict, Counter
import csv
import io
import numpy as np
from cases import example
from replay_inputs import OUT, PROOF, contents

MODELS=('qwen3_vl_8b','internvl35_4b')
SEED=20261113
TARGET=OUT/'tables/within_choice.csv'

def matching(rows,scope,design):
    blocks=defaultdict(lambda:[[],[]])
    for p,q,g,dis,ans,dup,open_,effect in rows:
        if not dis or (scope!='primary' and dup) or (scope=='clear' and open_):
            continue
        tag=(p,g,dis)[:design]
        blocks[tag][ans].append(effect)
    matched=defaultdict(list)
    original=[0,0]
    for key,(wrong,both) in sorted(blocks.items()):
        if not wrong or not both:
            continue
        original[0]+=len(wrong)
        original[1]+=len(both)
        matched[key[0]].append([np.mean(wrong),np.mean(both)])
    n=len(matched)
    avg=np.array([np.mean(v,axis=0) for v in matched.values()])*100
    result=dict(items=n,strata=sum(map(len,matched.values())),wrong_n=original[0],both_n=original[1],
                wrong_pp='',both_pp='',difference_pp='',lo='',hi='')
    if not n:
        return result
    result['wrong_pp'],result['both_pp']=avg.mean(axis=0)
    d=avg[:,1]-avg[:,0]
    result['difference_pp']=d.mean()
    if n>=10:
        indexes=np.random.default_rng(SEED).integers(0,n,size=(10000,n))
        result['lo'],result['hi']=np.quantile(d[indexes].mean(axis=1),(.025,.975))
    return result

def compute():
    data=None
    ids=None
    totals=Counter()
    for model in MODELS:
        u={r['id']:r for r in contents(PROOF/f'{model}_bridge24.jsonl.gz') if r['primary2']}
        assert len(u)==3545
        if data is None:
            ids=set(u)
            _,data=example(ids,False)
        assert set(data)==ids==set(u)
        rows=[]
        observed=Counter()
        for k,r in sorted(u.items()):
            p,q,g=k.rsplit('::',2)
            w=data[k]['new']
            y=r['gold2']
            dis=tuple(c for c in 'ABCD' if c!=y and w['R'][c]!=w['T'][c])
            ans=w['R'][y]!=w['T'][y]
            category=(('none','correct_only'),('wrong_only','correct_and_wrong'))[bool(dis)][ans]
            observed[category]+=1
            assert category==r['answer_edit']
            dup=any(len({w[t][c] for c in 'ABCD'})<4 for t in 'ORT')
            assert dup==bool(r['dup2'])
            _,rr,rt,tr,tt=(int(lab==y) for lab in r['v']['post'][0])
            effect=(rr-rt+tr-tt)/2
            if not dis and not ans:
                assert not effect
            totals[model]+=effect
            rows.append((p,q,g,dis,ans,dup,r['pending'],effect))
        assert observed==dict(none=1543,correct_only=138,wrong_only=672,correct_and_wrong=1192)
        for scope in ('primary','unique','clear'):
            for j,key in enumerate(('item','item_gui','item_gui_distractor_slots'),1):
                yield dict(model=model,scope=scope,block=key,seed=SEED,**matching(rows,scope,j))
    assert totals==dict(qwen3_vl_8b=(2916-2773+2782-2685)/2,internvl35_4b=(2639-2527+2499-2426)/2)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--write',action='store_true')
    a=ap.parse_args()
    result=list(compute())
    buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=list(result[0]),lineterminator='\n')
    w.writeheader()
    for r in result:
        w.writerow({k:round(float(v),7) if isinstance(v,(float,np.floating)) else v for k,v in r.items()})
    if a.write:
        TARGET.write_bytes(buf.getvalue().encode())
    assert TARGET.read_bytes()==buf.getvalue().encode()
    print('Verified',len(result),'within-item contrasts')
if __name__=='__main__':
    main()

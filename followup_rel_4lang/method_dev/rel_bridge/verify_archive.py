"""Replay the published paired comparisons using only the compact ledger and NumPy."""
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from .estimates import summarize, linked_effects, scope_effects, source_effects, subsets, contrasts


def verify(directory):
    if not __debug__:
        raise ValueError('Assertions required')
    provenance=json.loads((directory/'provenance.json').read_text())
    for k in ('summary','decisions'):
        assert hashlib.sha256((directory/('summary.json' if k=='summary' else 'decisions.json.gz')).read_bytes()).hexdigest()==provenance[k]
    report=json.loads((directory/'summary.json').read_text())
    with gzip.open(directory/'decisions.json.gz','rt') as src:
        data=json.load(src)
    assert sum(v['receipt']['fresh_plan'] for v in provenance['stages'].values())==report['inferences']
    comparisons={}
    for part,n in [('ground',1896),('factorial',4174),('scope',4740)]:
        lines=data[part]
        assert len(lines)==n==len({r[0] for r in lines})
        rows=[dict(id=r[0]) for r in lines]
        for m,refs in report[part].items():
            if part=='ground':
                raw=[]
                for k,gold,(w,h),(x,y,b,d),scores in lines:
                    points,mcq=scores[m]
                    hit=[int(pt is not None and x<=pt[0]*w/1000<=b and y<=pt[1]*h/1000<=d) for pt in points]
                    raw.append(hit+[int(t==gold) for t in mcq])
                masks={k:np.array(a,dtype=bool) for k,a in data['ground_masks'].items()}
                v=summarize(rows,['O','R','V1','Inline','mcq_O','mcq_V1'],raw,linked_effects,masks)
                assert set(v)==set(refs)
                comparisons[m]=linked_effects(np.array(raw))
                for subset,mask in {**subsets(rows),**masks}.items():
                    for key in ('n','items','correct','pp','wins_losses'):
                        assert refs[subset][key]==v[subset][key],(part,m,subset,key)
                    a,_,b,_,c,d=np.array(raw)[mask].T
                    joint=np.bincount(4*(2*a+b)+2*c+d,minlength=16).reshape(4,4)
                    assert refs[subset]['ground_by_mcq_00_01_10_11']==joint.tolist()
                    assert refs[subset]['both_recovered']==joint[1,1]
                    assert refs[subset]['both_wrong_at_O']==joint[:2,:2].sum()
            else:
                for idx,metric in enumerate(['label','first']):
                    x=[[int(ans[idx]==gold) for ans in scores[m]] for k,gold,_,scores in lines]
                    if part=='factorial':
                        extra={k:np.array([r[2]==k for r in lines]) for k in ('same','stem','options','both')}
                        v=summarize(rows,['O','RR','RT','TR','TT'],x,source_effects,extra,equal=True)
                    else:
                        extra={'edited_options':np.array([r[2] for r in lines])}
                        v=summarize(rows,['original','proposed','options_only','stem_options'],x,scope_effects,extra)
                    for subset in v:
                        for key,val in v[subset].items():
                            assert refs[metric][subset][key]==val,(part,m,metric,subset,key)
    if len(comparisons)==2:
        q,iv=(comparisons[k] for k in ('qwen3_vl_8b','internvl35_4b'))
        ids=[r[0].rsplit('::',2)[0] for r in data['ground']]
        assert report['ground_model_difference_IV_minus_QW']==contrasts(ids,{k:iv[k]-q[k] for k in q})
    print('Paired accuracy and intervals verified for grounding, naming and editing scope.')


if __name__=='__main__':
    verify(Path(__file__).resolve().parent.parent/'reports/rel_bridge')

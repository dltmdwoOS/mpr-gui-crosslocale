"""Estimate cross-model differences on the same MCQ inputs, using the CPU archive."""
import gzip
import json
from pathlib import Path

import numpy as np

from .estimates import contrasts, scope_effects, source_effects, subsets

ROOT=Path(__file__).resolve().parents[1]/'reports/rel_bridge'
QW,IV='qwen3_vl_8b','internvl35_4b'


def calculate(data):
    out={}
    for part,fun,n in (('factorial',source_effects,4174),('scope',scope_effects,4740)):
        raw=data[part]
        ids=np.array([k.rsplit('::',2)[0] for k,_,_,_ in raw])
        assert len(raw)==n and len(set(r[0] for r in raw))==n
        scores={}
        for m in (QW,IV):
            y=np.array([[int(q==gold) for q,_ in arms[m]] for _,gold,_,arms in raw])
            scores[m]=fun(y)
        delta={k:v-scores[IV][k] for k,v in scores[QW].items()}
        if part=='scope':
            kept=np.array([not row[2] for row in raw])
            assert sum(kept)==312
            out['unchanged_options']={m:dict(
                label_flips=sum(1 for k,gold,edit,arms in raw
                                if not edit and arms[m][1][0]!=arms[m][3][0]),
                net_correct=int(scores[m]['both_V1'][kept].sum())) for m in (QW,IV)}
        groups=subsets([dict(id=k) for k,_,_,_ in raw])
        out[part]={group:contrasts(ids[mask],{k:v[mask] for k,v in delta.items()})
                   for group,mask in groups.items()}
    return out


if __name__=='__main__':
    if not __debug__:
        raise ValueError('Assertions required')
    with gzip.open(ROOT/'decisions.json.gz','rt') as f:
        result=calculate(json.load(f))
    target=ROOT/'paired_models.json'
    if target.exists():
        assert result==json.loads(target.read_text())
    target.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print('Differences in paired effects, Qwen3-VL-8B minus InternVL3.5-4B')
    print(result['factorial']['all'],result['factorial']['thai_gui']['RR_TT'])
    print(result['scope']['all'],result['unchanged_options'])

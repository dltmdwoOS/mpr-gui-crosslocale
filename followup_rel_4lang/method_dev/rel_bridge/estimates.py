"""Paired bootstrap of directional rows clustered by semantic item."""
import numpy as np


def contrasts(ids, values, *, equal=False, seed=20261109):
    _, which = np.unique(ids, return_inverse=True)
    counts = np.bincount(which)
    x = np.asarray(list(values.values()), dtype=np.float64).T
    assert x.shape == (len(ids), len(values)) and np.isfinite(x).all()
    sums = np.zeros((len(counts), x.shape[1]))
    np.add.at(sums, which, x)
    if equal:
        sums /= counts[:,None]
        counts = np.ones(len(counts))
    rng = np.random.default_rng(seed)
    samples = []
    for _ in range(50):
        idx = rng.integers(0,len(counts),size=(200,len(counts)))
        samples.append(sums[idx].sum(1)/counts[idx].sum(1)[:,None])
    mean = sums.sum(0)/counts.sum()
    out = np.vstack([mean, np.percentile(np.concatenate(samples),[2.5,97.5],axis=0)])*100
    return {k:[round(float(z),7) for z in arr] for k,arr in zip(values,out.T,strict=True)}


def source_effects(x):
    o,rr,rt,tr,tt = x.T
    stem=(rr-tr+rt-tt)/2
    opts=(rr-rt+tr-tt)/2
    assert np.all(stem+opts==rr-tt)
    return dict(RR_TT=rr-tt,stem=stem,options=opts,stem_minus_options=stem-opts,
                interaction=rr-rt-tr+tt,RR_O=rr-o,TT_O=tt-o,
                stem_given_R=rr-tr,stem_given_T=rt-tt,opts_given_R=rr-rt,opts_given_T=tr-tt)


def scope_effects(x):
    o,v,b,h=x.T
    return dict(both_V1=h-v,options_O=b-o,V1_O=v-o,both_O=h-o,interaction=h-v-b+o)


def linked_effects(x):
    o,r,v,h,mcq,edited=x.T
    return dict(ground=v-o,MCQ=edited-mcq,gap=(v-o)-(edited-mcq),R_O=r-o,
                R_V1=r-v,Inline_V1=h-v)


def subsets(rows):
    src,gui=np.array([row['id'].rsplit('::',2)[1:] for row in rows]).T
    return {'all':np.ones(len(rows),bool),'thai_gui':gui=='th','thai_query':src=='th',
            'no_thai':(src!='th') & (gui!='th')}


def summarize(rows, names, x, effects, extra=None, equal=False):
    x = np.asarray(x,dtype=np.int32)
    assert x.shape==(len(rows),len(names)) and set(np.unique(x))<={0,1}
    items=np.array([v['id'].rsplit('::',2)[0] for v in rows])
    summary={}
    subsets0=subsets(rows)
    if extra:
        subsets0.update(extra)
    for group,mask in subsets0.items():
        if not mask.any():
            continue
        ids=items[mask]
        diffs=effects(x[mask])
        res=dict(n=len(ids),items=len(set(ids)),correct=dict(zip(names,x[mask].sum(axis=0).tolist())),
                 pp=contrasts(ids,diffs),wins_losses={k:[int(sum(v>0)),int(sum(v<0))]
                     for k,v in diffs.items() if np.isin(v,[-1,0,1]).all()})
        if equal:
            res['equal_item_pp']=contrasts(ids,diffs,equal=True,seed=20261113)
        summary[group]=res
    return summary

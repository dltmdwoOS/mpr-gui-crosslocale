"""Check the retrospective contrasts separately from the within-run factorial."""
from collections import Counter
import io
import json
import sys
import numpy as np

from .models import ROOT,WORK,save,log,ARCHIVE,memory
from .queue import rows_for
from .estimates import contrasts

sys.path.insert(0,str(ROOT/'evidence_review_20261229/checks'))
import lib as prior


def read_rows(model,kind):
    for seg in prior.segments(model):
        if model=='internvl35_8b' and seg=='old' and kind=='rel':
            continue
        path,b,config=prior.extract(model,kind,seg)
        assert prior.sha(b)==prior.js(prior.analysis(model)+'results.json')['provenance']['inputs'][kind+'_'+seg]
        for line in io.BytesIO(b):
            rec=json.loads(line)
            assert bool(rec['generation_correct'])==(rec['gold_answer']==rec['parsed_generated_label'])
            yield rec
        del b


def paired(sub, values):
    ids=sorted(sub)
    item=[k.rsplit('::',2)[0] for k in ids]
    data={name:[col[k] for k in ids] for name,col in values.items()}
    return dict(n=len(ids),items=len(set(item)),pair=contrasts(item,data),
                item=contrasts(item,data,equal=True,seed=20261113))


def by_exposure(old,eligible):
    # Condition on the observed text difference only. Resample whole items,
    # keeping the independent-mix target weights fixed across bootstrap draws.
    weights=np.array([396,334,432],dtype=float)/1162
    rng=np.random.default_rng(20261109)
    effects={}
    result={}
    for dep,n in [('dependent',8922),('independent',1792)]:
        keys=sorted(k for k in eligible if eligible[k][1]==dep)
        assert len(keys)==n
        items=sorted({k.rsplit('::',2)[0] for k in keys})
        index={v:i for i,v in enumerate(items)}
        y=np.zeros((len(items),8))
        for k in keys:
            gold,_,change=eligible[k]
            j=index[k.rsplit('::',2)[0]]
            y[j,change]+=int(old[k,'R']==gold)-int(old[k,'O']==gold)
            y[j,4+change]+=1
        boot=[]
        for _ in range(50):
            idx=rng.integers(0,len(items),(200,len(items)))
            boot.append(y[idx].sum(1))
        scaled=np.vstack([y.sum(0),*boot])
        hits,counts=scaled[:,:4],scaled[:,4:]
        assert np.all(counts[:,1:]>0)
        effects[dep]=np.column_stack([hits.sum(1)/counts.sum(1),
                                     hits[:,1:].sum(1)/counts[:,1:].sum(1),
                                     (hits[:,1:]/counts[:,1:])@weights,
                                     hits[:,1:]/counts[:,1:]])*100
        result[dep+'_counts']=counts[0].astype(int).tolist()
        result[dep+'_unchanged_net']=int(hits[0,0])
    effects['D_minus_I']=effects['dependent']-effects['independent']
    for dep,v in effects.items():
        result[dep]=dict(zip(['all','changed','standardized','stem','options','both'],
                            np.vstack([v[0],np.percentile(v[1:],[2.5,97.5],axis=0)]).T.tolist()))
    return result


def audit(model,rows,dev,development,eligible):
    held={v['id']:v for v in rows}
    independent=prior.js(prior.analysis(model)+'results.json')['rel']['generation_correct']['all6']['independent']['R_minus_O']
    old,follow={},{}
    source=prior.one('^method_6lang_fixedL_20261125/results/heldout/'+model+'/.*/OT/full/predictions.jsonl.gz')
    for v in prior.jl(source):
        k=v['pair_id']
        if k not in held:
            continue
        a={'M_S':'O','M_H':'TT'}[v['condition']]
        assert v['question']==held[k]['texts'][a] and v['gold_answer']==held[k]['gold']
        assert (k,a) not in follow
        follow[k,a]=v['parsed_generated_label']
    assert len(follow)==2*len(held)
    for v in read_rows(model,'rel'):
        k=v['pair_id']
        a=v['condition']
        if k not in eligible or a not in ('O','R'):
            continue
        assert (k,a) not in old
        old[k,a]=v['parsed_generated_label']
        if k in held:
            assert held[k]['gold']==v['gold_answer']
            assert v['question']==held[k]['texts']['RR' if a=='R' else 'O']
    labels = {}
    for v in read_rows(model,'expa'):
        k=v['pair_id']
        a=v['condition'][0]
        if a in ('R','T') and (k,a) in dev:
            assert dev[k,a]['question'] in v['rendered_prompt'] and v['gold_answer']==dev[k,a]['gold_answer']
            labels[k,a]=int(v['generation_correct'])
    assert len(labels)==9480
    values={k:labels[k,'R']-labels[k,'T'] for k in development}
    d=paired(development,{'R_T':values})
    ids=sorted(set(held)&{k for k,a in old if a=='R'})
    assert len(ids)==(2499 if model=='internvl35_8b' else 4174)
    assert all((i,'O') in old for i in ids)
    a,b,r,t=np.array([[int(ans==held[i]['gold']) for ans in (old[i,'O'],follow[i,'O'],old[i,'R'],follow[i,'TT'])]
                      for i in ids]).T
    h=paired(ids,{'R_T':dict(zip(ids,r-t)), 'O_drift':dict(zip(ids,a-b)),
                  'R_O_minus_T_O':dict(zip(ids,(r-a)-(t-b)))})
    h.update(O_same_correct=int(sum(a==b)),O_same_label=sum(old[i,'O']==follow[i,'O'] for i in ids),
             input_path=source,partial=len(ids)<4174)
    exposure=None if h['partial'] else by_exposure(old,eligible)
    if exposure:
        assert np.isclose(exposure['independent']['all'][0],independent['est_pp'])
    did=exposure['D_minus_I']['all'] if exposure else None
    return dict(held=h,dev_distinct=d,independent_historical=independent,dependency_interaction=did,exposure=exposure)


def main():
    assert ARCHIVE==prior.A and memory()['headroom_gib']>10
    held=rows_for('factorial')
    dev={(r['pair_id'],r['condition'][0]):r for name in ['OR','T']
         for r in prior.jl(prior.Y+name+'_gemma_conditions.jsonl.gz')}
    assert len(dev)==14220
    flags=Counter()
    ids=set()
    for k in {k for k,a in dev}:
        repeated=''.join(a for a in 'ORT' if len(set(dev[k,a]['options'].values()))<4)
        flags[repeated or 'distinct']+=1
        if not repeated:
            ids.add(k)
    log('dev option collisions',flags)
    assert len(ids)==4716
    assert not {k.rsplit('::',2)[0] for k in ids} & {x['id'].rsplit('::',2)[0] for x in held}
    grouped={}
    for r in prior.jl(prior.Q+'conditions_6lang.jsonl.gz'):
        if not r['matched'] and not r['source_issue'] and r['condition'] in ('O','R'):
            grouped.setdefault(r['pair_id'],{})[r['condition']]=r
    eligible={}
    for k,obs in grouped.items():
        o,r=obs['O'],obs['R']
        change=int(o['question_stem']!=r['question_stem'])+2*int(o['options']!=r['options'])
        assert o['gold_answer']==r['gold_answer'] and o['text_dependency']==r['text_dependency']
        eligible[k]=(o['gold_answer'],o['text_dependency'],change)
    del grouped
    output=dict(archive=ARCHIVE, option_duplicates=dict(flags),models={})
    for m in prior.M:
        result=audit(m,held,dev,ids,eligible)
        output['models'][m]=result
        log(m,result['held']['n'],result['held']['item']['R_T'],result['dev_distinct']['item']['R_T'])
    save(WORK/'historical.json',output)


if __name__=='__main__':
    main()

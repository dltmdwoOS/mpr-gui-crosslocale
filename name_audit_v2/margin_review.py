"""Prior 0.05 threshold study: keep real changed-batch measures separate from imputed zeros."""
import sys, sqlite3, tempfile
from contextlib import closing
from tables24 import *
sys.path.insert(0,str(M/'artifacts/ocr_embedding_bottleneck_v1'))
import margin_solver_delta as m
def check():
    folder=m.OUT
    receipt=read(folder/'contract.json')
    assert receipt['plan_sha256']==filehash(folder/'plan.json')
    assert receipt['runner_sha256']==filehash(Path(m.__file__))
    assert receipt['execution']=='cuda'
    real=read(folder/'plan.json')
    with tempfile.TemporaryDirectory(dir=X)as tmp:
        # Same generator, fresh isolated scratch. Never call run().
        queue=m.plan(Path(tmp))
        assert read(Path(tmp)/'plan.json')==real
    orig=read(folder/'results.json')
    with closing(sqlite3.connect(f"file:{folder/'solver.sqlite'}?mode=ro",uri=True)) as db:
        data={k:json.loads(body)for k,body in db.execute('select key,body from completed')}
    pred={}
    used=Counter()
    profile=receipt['model_config']['prompt_profile']
    for start,aliases,chunk in m.batches(queue):
        records=data.pop(f"{start}:{aliases[0]}")
        used[aliases[0]]+=4
        for (k,item),z in zip(chunk,records,strict=True):
            assert k==z['key'] and z['status']=='success' and z['batch_size']==4
            assert m.build_prompt_text(item['question'],profile) in z['rendered_prompt']
            assert (item['gold_answer']==z['parsed_generated_label'])==z['generation_correct']
            assert (item['gold_answer']==z['scored_predicted_label'])==z['scoring_correct']
            for a in aliases:
                assert (k,a) not in pred
                pred[k,a]=z
    assert sum(used.values())==orig['run']['actual_gpu_rows']and not data
    assert {k:v for k,v in orig.items()if k!='run'}==m.summarize(queue,pred)
    return pred,queue,orig,used
def effects(x):
    o,g,c=x.T
    return dict(global_minus_baseline=g-o,conditional_minus_baseline=c-o,conditional_minus_global=c-g)
def main():
    pred,queue,orig,used=check()
    u=meta(True)
    ids=sorted(k for k in queue['order'] if k not in queue['fillers'])
    whole=sorted(k for k,r in u.items()if r['split']=='follow')
    assert len(whole)==6200
    assert len(ids)==orig['generated']['union_changed']['n_pairs']
    masks={a:set(k for k in ids if a in queue['rows'][k]['changed'])for a in m.ARMS}
    assert len(masks[m.ARMS[1]])==558 and len(masks[m.ARMS[2]])==75
    assert all(queue['rows'][k]['gold_answer']==u[k]['gold1'] and queue['rows'][k]['image_sha256']==u[k]['sha']for k in queue['order'])
    table=[]
    for field,metric,tag in [('parsed_generated_label','generation','generated'),('scored_predicted_label','first','scored')]:
        labels=[[pred[k,a][field]for a in m.ARMS]for k in ids]
        y1=pa.score(labels,pa.gold(u,ids,'gold1'))
        y2=pa.score(labels,pa.gold(u,ids,'gold2'))
        miss=pa.invalid(labels)
        table.extend(pa.audit_sets(u,ids,y1,y2,[True]*len(ids),[u[k]['keep']for k in ids],
                      'margin_changed',QW,list(m.ARMS),effects,bad=(miss,miss),metric=metric,
                      source='heldout_margin_batch4',masks={a:np.array([k in masks[a]for k in ids]) for a in m.ARMS[1:]}))
        key={k:i for i,k in enumerate(ids)}
        xs=[np.array([[int(y[key[k],j]-y[key[k],0]) if k in masks[a]else 0 for j,a in enumerate(m.ARMS)]for k in whole])for y in (y1,y2)]
        aa=pa.audit_sets(u,whole,*xs,[True]*len(whole),[u[k]['keep']for k in whole],
                         'margin_zero_estimate',QW,list(m.ARMS),effects,metric=metric,source='delta_estimate_zero_when_same_input')
        aa=[z for z in aa if not z['statistic'].startswith('accuracy_')]
        for z in aa:
            if z['sample']=='v1':
                assert np.allclose([z[n]for n in ['estimate','lo','hi']],
                   orig['estimated_full_heldout_delta_pp_from_changed_questions'][tag][z['statistic']],atol=.000501,rtol=0)
        table.extend(aa)
    write('margin_changed',table)
    writecsv(D/'margin_changed_check.csv',[dict(model=QW,arm=a,changed=len(masks[a]),executed=used[a],logical=len(ids),filler=len(queue['fillers']),plan_sha=filehash(m.OUT/'plan.json'))for a in m.ARMS])
    print(now(),used,len(table))
if __name__=='__main__':main()

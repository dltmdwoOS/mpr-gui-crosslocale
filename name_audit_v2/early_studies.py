"""Trace early generation MCQs and separate generated failures from manual reference interventions."""
from tables24 import *
from followup_rel_4lang.method_dev.heldout_followup import qgo_rescore as qr,qgo_baseline as qb
from followup_rel_4lang.method_dev.heldout_followup.labse_solver_study import input_id,read_labels
from compile24 import universe
from autos24 import REP,relid
import sys
ARCH=M/'artifacts'
LOCAL={
'early_extract':('redesign_overnight_v1','screen_queue','screen_solve'),
'early_edited':('redesign_overnight_v1','extension_queue','extension_solve'),
'early_repaired_json':('redesign_gemma_replay_v1','queue','extension_solve'),
'early_options':('query_options_qwen3_8b_top1_v1','solver_queue','solver'),
'early_rstem':('rstem_embedding_v1','solver_queue','solver'),
'early_matching':('labse_solver_study_v1','solver_queue','solver'),
'early_no_margin':('labse_solver_no_margin_v1','solver_queue','solver')}
STEM=list(LOCAL)[-3:]
def load(name):
    job,file,stage=LOCAL[name]
    d=ARCH/job
    path=d/(file+'.json')
    x=read(path);p=d/stage;c=read(p/'contract.json');rep=read(p/'result.json')
    assert not c['mock']and not rep['mock'] and c['queue']==sha(json.dumps(x,ensure_ascii=False))
    assert rep['columns']==list(x['arms'])
    return x,p,c,rep

def template(arms,contrasts):
    def eff(x):return {f'{a}_{b}':x[:,arms.index(a)]-x[:,arms.index(b)]for a,b in contrasts}
    return eff
def simulate(u,ids,answers,arms,eff,name,m,metric='generation',extra=None,only=False):
    y0=pa.score(answers,v1_original(u,ids));y1=pa.score(answers,v2_label(u,ids))
    bad=~np.isin(answers,list('ABCD'))
    y=np.ones(len(ids),bool)
    keep=flags(u,ids,lambda v:v['keep'])
    if only:return pa.data(ids,y0,'v1',name,m,arms,eff,bad,metric,source='historical inputs')
    return pa.audit_sets(u,ids,y0,y1,y,keep,name,m,arms,eff,(bad,bad),metric=metric,source='reused original responses',masks=extra)
def individual(u,tab,summary,proof,name):
    x,p,c,rep=load(name)
    saved=read_labels(p/'predictions.sqlite')
    ids=sorted(x['rows'])
    assert x['controls'].keys()==x['rows'].keys()
    arms=list(x['arms'])
    sigs=set()
    count=Counter();answers=[]
    changed=set()
    for k in ids:
        z=u[k]
        assert x['rows'][k]['image_sha256']==z['sha']and x['controls'][k]['gold']==z['gold1']
        known={}
        if not x.get('fresh'):
            known={x['controls'][k][a][0]:x['controls'][k][a][1] for a in ('P1_S','O')}
        ans=[];hashes=[]
        for a in arms:
            q=x['arms'][a][k];sig=input_id(x,k,q)
            hashes.append(sig)
            if a in ('O','R_stem','F_stem'):
                def prompt(ed):
                    arg=z[ed]
                    return join({**arg['O'],Q:arg[a[0]][Q]})
                assert prompt('v1')==q
                if prompt('v2')!=q:
                    assert a=='R_stem'
                    changed.add(k)
            if known and a in ('O','P1_S'):
                assert q==x['controls'][k][a][0];v=x['controls'][k][a][1]
            elif q in known:v=known[q]
            else:
                sigs.add(sig);v=saved[sig]
            count[a]+=v is not None;ans.append(v)
        proof.append([name,k,arms,ans])
        answers.append(ans)
    assert set(saved)==sigs and dict(rep['parsed'])==count and rep['distinct_new_inputs']==len(saved)
    assert pa.score(answers,v1_original(u,ids)).sum(0).tolist()==rep['overall']['correct']
    eff=template(arms,x['contrasts'])
    stats=simulate(u,ids,answers,arms,eff,name,QW,only=bool(changed))
    current={r['statistic']:r for r in stats if r['sample']=='v1'}
    for key,old in rep['overall']['effects_pp'].items():
        r=current[key.replace('_minus_','_')]
        assert np.max(np.abs(np.asarray(old)-[r['estimate'],r['lo'],r['hi']]))<.000501
    tab+=stats
    if changed:
        assert name in STEM and len(changed)==168
        # R_stem labels in this run are v1 only. For other inputs rekey exactly.
        present=[a for a in arms if a!='R_stem']
        re=[r for r in x['contrasts']if set(r)<=set(present)]
        new=np.array(answers,dtype=object)[:,[arms.index(a)for a in present]]
        tab+=simulate(u,ids,new,present,template(present,re),name+'_invariant',QW)
    for a in arms:
        summary.append(dict(experiment=name,arm=a,model=QW,n=len(ids),original_replay_keys=len(sigs),
                     changed=len(changed)if a=='R_stem'else 0,after=sum(u[k]['keep']for k in ids),
                     stage='stem_supplement'if changed and a=='R_stem'else 'regrade',queue=c['queue'],source=filehash(p/'predictions.sqlite')))

def thinking(u,tab):
    root=ARCH/'qgo_mpr_gui_pilot24_v1'
    add=ARCH/'rel_thinking_b3_b4_v1/thinking'
    conf=read(root/'contract.json')
    plan=read(add/'plan.json');ref=read(add/'reference.json')
    assert filehash(root/'inputs.jsonl.gz')==conf['manifest_sha256']==plan['original_manifest_sha256']
    assert filehash(add/'inputs.jsonl.gz')==plan['proposed_manifest_sha256']
    orig=list(objs(root/'inputs.jsonl.gz'));new=list(objs(add/'inputs.jsonl.gz'))
    selected=set(ref['scored_ids'])
    real=read(qr.SAMPLE)
    allitems={item for group in real.values()for item in group}
    assert {v['pair_id']for v in orig if v['parallel_id']in allitems}==selected
    edits={v['pair_id']:v for v in objs(REP/'rel/localized_questions.jsonl.gz')if v['dimension']=='rel'and v['pair_id']in selected}
    for x,y in zip(orig,new,strict=True):
        k=relid(x)
        assert x['image_sha256']==u[k]['sha'] and x['gold_answer']==u[k]['gold1']
        a=u[k]['v1']['O']
        assert qb.prompt({Q:a[Q],'options':{i:a[i]for i in 'ABCD'}})==x['question_raw']
        if x['pair_id']in selected:assert y==dict(x,question_raw=qb.prompt(edits[x['pair_id']]))
        else:assert x==y
    n=plan['batch_size']
    assert n==4 and len(orig)==768 and len(selected)==710
    assert plan['rerun_batch_offsets']==[j for j in range(0,len(new),n)if new[j:j+n]!=orig[j:j+n]]
    subset=[r for j in plan['rerun_batch_offsets']for r in new[j:j+n]]
    a,b=[qr.read_predictions(root,s,orig,n)for s in ('qgo','thinking')]
    alt=qr.read_predictions(add,'proposed',subset,n)
    assert len(a)==len(b)==768 and len(alt)==plan['rerun_rows']==564
    cc=b|alt;old=read(root/'reporting_summary.json');other=read(add/'summary.json')
    ids=[relid(y)for y in orig if y['pair_id']in selected]
    masks={s:flags(u,ids,lambda z:z['dep']==s) for s in ('dependent','independent')}
    proof=[]
    for idx,metric in enumerate(('final_answer_accuracy','bracket_format_accuracy')):
        col=[[qr.answer_labels(data[x['pair_id']]['response'])[idx]for data in (a,b,cc)]for x in orig if x['pair_id']in selected]
        v=pa.score(col,v1_original(u,ids)).sum(0).tolist()
        assert v[:2]==old['groups']['all'][metric]['correct'] and v[1:]==other[metric]['all']['correct']
        tab+=simulate(u,ids,[x[:2]for x in col],['QGO','Thinking'],lambda x:dict(QGO_Thinking=x[:,0]-x[:,1]),'qgo_pilot24','QGO/Thinking',metric,extra=masks)
        tab+=simulate(u,ids,[x[1:]for x in col],['O','V1'],pa.first,'thinking_pilot24','Qwen3-VL-8B-Thinking',metric,extra=masks)
        proof.extend([metric,k,v]for k,v in zip(ids,col,strict=True))
    rowsz(PROOF/'qgo_labels.jsonl.gz',proof)
    abandoned=ARCH/'qgo_mpr_gui_v1';f=list(objs(abandoned/'inputs.jsonl.gz'))
    inc=qr.read_predictions(abandoned,'qgo',f,n)
    for y in f:
        k=relid(y)
        a=u[k]['v1']['O']
        assert qb.prompt({Q:a[Q],'options':{i:a[i]for i in 'ABCD'}})==y['question_raw']
        assert y['image_sha256']==u[k]['sha'] and y['gold_answer']==u[k]['gold1']
    assert len(inc)==40 and len(f)==6200
    save(D/'qgo_trace.json',dict(full=len(f),interrupted=len(inc),planned=len(orig),scored=len(selected),v2=sum(u[k]['keep']for k in ids),
                    edited=sum(x!=y for x,y in zip(orig,new)),fresh=len(alt),padded=len(orig)-len(selected)))
def main():
    u=universe(True);tab=[];summary=[];proof=[]
    for name in LOCAL:
        individual(u,tab,summary,proof,name)
        print(name,'ok',flush=True)
    thinking(u,tab)
    write('early_studies',tab)
    rowsz(PROOF/'designs.jsonl.gz',proof)
    writecsv(D/'designs.csv',summary)
    print('Full answer replay and QGO',len(tab))
if __name__=='__main__':main()

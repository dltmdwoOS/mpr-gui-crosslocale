"""Anchor-marked localization and independent auto scope. No changed classifier inputs."""
from tables24 import *
from screen_overlay import BOX
from revise import INDEX
from followup_rel_4lang.grounding_eval import run_qwen3_grounding as g
from followup_rel_4lang.method_dev.rel_bridge import protocol as prot
from followup_rel_4lang.method_dev.rel_bridge.estimates import subsets
import re,sys
BASE=M.parent/'grounding_eval'
POS=M.parent/'results/grounding_protocol_inputs_v3/grounding_pairs.jsonl'
GT=BASE/'annotations_20261103/grounding_gt_draft_170.json'
PRE=EARLY/'grounding_main_orcf'
LINK='O R V1 Inline mcq_O mcq_V1'.split()
OPT='original proposed options_only stem_options'.split()
ARMS='ORCF'
def point(pt,sz,box):
    if pt is None:return 0
    x,y=pt
    assert 0<=x<=1000 and 0<=y<=1000
    w,h=sz
    a,b,c,d=box
    assert 0<=a<c<=w and 0<=b<d<=h
    return int(a<=x*w/1000<=c and b<=y*h/1000<=d)
def short():
    groups=jsonz(PRE/'input_plan.json.gz')
    control=read(PRE/'run_contract.json')
    assert control['prompt_template']==g.PROMPT
    z=defaultdict(dict)
    it=objs(PRE/'predictions.jsonl.gz')
    for batch in groups:
        for r in batch['trials']:
            t=next(it)
            assert all(t[k]==v for k,v in r.items()) and t['trial_id']==t['pair_id']+'::'+t['condition']
            assert g.PROMPT.format(text=t['marked_text']) in t['rendered_prompt']
            k,a=t['pair_id'],t['condition']
            s=prot.score('pilot',t['raw_output'],t)
            for name in ['valid_output','point_1000','point_in_gt_box']:assert s[name]==t[name]
            assert a not in z[k] and point(t['point_1000'],t['image_size'],t['gt_bbox'])==int(t['point_in_gt_box'])
            z[k][a]=t
    assert not next(it,None) and len(z)==1896 and all(len(r)==4 for r in z.values())
    return z
def validate(u,ledger):
    from followup_rel_4lang.method_dev.rel_bridge import analyze as an
    from compile24 import maps
    v1,_,_,v2=maps()
    src=pics()
    ann=read(GT);gt=ann['annotations'];plan=ann['gt_assembly']
    excluded={pid(r)for r in plan['excluded_items']}
    pilot=set(plan['pilot_item_ids'])
    assert len(set(gt)|excluded)==179 and len(excluded)==9 and len(pilot)==12
    xyz=[(INDEX.index(p),p,l,d)for p,v in gt.items()for l,d in v.items()]
    assert len(xyz)==680 and {p for p in gt if p not in pilot}=={keys(r[0])[0]for r in ledger['ground']}
    multi=set()
    for i,p,l,a in xyz:
        assert a['image_sha256']==src[p,l]['sha'] and a['image_size']==src[p,l]['wh']
        assert a['anchor_phrase']==v1[i]['spans'][l][Q][0]['text']==v2[i]['spans'][l][Q][0]['text']
        if len(v2[i]['spans'][l][Q])>1:multi.add(i)
    assert multi=={190,271}
    anchors={}
    for r in objs(POS):
        k=r['pair_id'];p,q,l=keys(k);i=INDEX.index(p)
        assert k not in anchors and r['image_sha256']==u[k]['sha']==gt[p][l]['image_sha256']
        for a,provider in [('O',q),('R',l)]:
            full=v2[i]['fields'][q][Q];mark=v2[i]['spans'][q][Q][0]
            phrase=v2[i]['spans'][provider][Q][0]['text']
            assert full[:mark['start']]+'<ref>'+phrase+'</ref>'+full[mark['end']:]==r['question_'+a]
        anchors[k]=r
    assert Counter(r['split'] for r in anchors.values())==dict(pilot=48,main=1896)
    earlier=short()
    des=BASE/'rtx4090_20261105/main_descriptors_draft_v2.json'
    reconstruction=g.build_groups('main',des)
    assert [r['trials']for r in reconstruction]==[r['trials']for r in jsonz(PRE/'input_plan.json.gz')]
    des=read(des)['descriptors']
    qa=an.rows_for('scope'); coords=an.rows_for('ground')
    assert len(qa)==4740 and len(coords)==1896 and an.selected()=='pilot_point'
    new_g=an.results(IV,'ground',coords); qg=an.qwen_ground(coords); ia=an.results(IV,'scope',qa)
    for nm,m in an.grounding_groups(coords,qa).items():assert m.astype(bool).tolist()==np.asarray(ledger['ground_masks'][nm],bool).tolist()
    disposition=[]
    for old,r,qw,iv in zip(ledger['ground'],coords,qg,new_g,strict=True):
        k,gold,sz,box,outputs=old
        p,q,l=keys(k);i=u[k]['index'];v=gt[p][l]
        assert k==r['id'] and r['gold']==gold==u[k]['gold1']
        assert r['sha256']==v['image_sha256']==u[k]['sha'] and sz==v['image_size']==r['image_size']
        assert v['bbox']==box==r['gt_bbox']
        if (i,l) in BOX:assert not u[k]['keep']
        extras=[]
        for a,ctx,name in [('O',q,q),('R',q,l),('C',l,q),('F',l,l)]:
            trial=earlier[k][a]
            txt=des[p][ctx].format(ref='<ref>'+v2[i]['spans'][name][Q][0]['text']+'</ref>')
            assert txt==trial['marked_text'] and trial['gt_bbox']==box and trial['image_size']==sz and trial['image_sha256']==u[k]['sha']
            unmarked=re.sub('</?ref>','',txt)
            if unmarked not in u[k]['v2'][a][Q]:
                assert unmarked in u[k]['v1'][a][Q] and i in multi and a in 'RC' and ctx in ('en','ru')
                extras.append(a)
            if a in 'OR':assert txt==r['texts'][a]
        for a in LINK[:4]:
            t=r['texts'][a]
            assert t.count('<ref>')==t.count('</ref>')==1
            assert re.sub('<ref>.*?</ref>','',t)==re.sub('<ref>.*?</ref>','',r['texts']['O'])
            user=prot.render('ground',t)
            assert user.count('START_TARGET ')==2 and user.count('END_TARGET')==2 and '<ref>'not in user
        for m,records in [(QW,qw),(IV,iv)]:
            assert [records[a]['point_1000']for a in LINK[:4]]==outputs[m][0]
        disposition.append(dict(pair_id=k,screen_hash=u[k]['sha'],GT=pack(box),source='existing_reference_box',
           status='rejected_box'if (i,l)in BOX else 'paired_keep'if u[k]['keep']else 'other_source_exclusion',
           additional_name=i in multi,unmarked_context_diff=''.join(extras),descriptor_changed=0,marked_anchor_changed=0,
           prompt_digest=sha(pack([(s,sha(prot.render('ground',r['texts'][s])),sha(g.PROMPT.format(text=r['texts'][s])))for s in LINK[:4]]))))
    assert sum(len(r['unmarked_context_diff'])for r in disposition)==24
    gzrows(D/'ground_inputs.csv.gz',disposition)
    selection=[]
    for p in sorted(set(gt)|excluded):
        i=INDEX.index(p)
        typ='pilot' if p in pilot else 'excluded' if p in excluded else 'main'
        selection.append(dict(index=i,parallel_id=p,historical=typ,reviewed_spans=pack([len(v2[i]['spans'][l][Q])for l in L[:4]]),
                       wrong_boxes=' '.join(l for j,l in BOX if j==i),
                       kept_directions=sum(u[k]['keep'] for k in anchors if keys(k)[0]==p)))
    writecsv(D/'selection.csv',selection)
    for old,r,iv in zip(ledger['scope'],qa,ia,strict=True):
        k,gold,offer,answers=old
        assert k==r['id'] and r['sha256']==u[k]['sha'] and gold==u[k]['gold1']
        o,v,b,h=[r['texts'][a]for a in OPT]
        assert o==join(u[k]['v2']['O'])==join(u[k]['v1']['O']) and offer==(b!=o)
        (stem,opts),(edit,stay),(fixed,choices),(x,y)=[t.split(' A: ',1)for t in (o,v,b,h)]
        assert x==edit and y==choices and fixed==stem and stay==opts
        assert all(answers[QW][i]==r['prior'][QW][a] and answers[IV][i]==[iv[a]['label'],iv[a]['first']]for i,a in enumerate(OPT))
    print('validated 179 selection, 680 anchors, 1944 marks, two linked panels and 4740 scope rows')
def matrix(x):
    a,_,v,_,b,c=x.T
    return np.bincount(4*(2*a+v)+2*b+c,minlength=16).reshape(4,4)
def linked(u,ledger):
    rows=ledger['ground']
    ids=[r[0]for r in rows]
    keep=flags(u,ids,lambda r:r['keep'])
    all1=np.ones(len(ids),bool)
    checks=[]
    table=[];answers=defaultdict(dict)
    masks={k:np.array(a,dtype=bool)for k,a in ledger['ground_masks'].items()}
    masks.update(single_reference=flags(u,ids,lambda r:r['index']not in (190,271)))
    masks.update(partition(ids,False))
    mcc={v[0]:v[3]for v in ledger['scope']}
    for model in (QW,IV):
        old=[];new=[];bad=[]
        for k,gold,sz,box,out in rows:
            pts,sol=out[model]
            assert sol==[a[0]for a in mcc[k][model][:2]] and gold==u[k]['gold1']
            val=[point(z,sz,box)for z in pts]
            old.append(val+[int(t==gold)for t in sol])
            new.append(val+[int(t==u[k]['gold2'])for t in sol])
            bad.append([int(v is None)for v in pts+sol])
        a,b,miss=map(pa.vec,(old,new,bad))
        answers[model]=a,b
        rec=pa.audit_sets(u,ids,a,b,all1,keep,'ground_link',model,LINK,pa.linked_effects,(miss,miss),'point+generation',
                          extra=True,masks=masks,source='v1_coordinates_and_labels')
        chk(rec,SUMMARY['ground'][model]['all'])
        for name,z,chosen in [('v1',a,all1),('common_v1',a,keep),('v2',b,keep)]:
            for group,flag in {'all':all1,**masks,**pa.subgroups(ids,u,True)}.items():
                idx=chosen&flag
                if not idx.any():continue
                mat=matrix(z[idx]);assert mat.sum()==idx.sum()
                if name=='v1'and group=='all':
                    assert mat.tolist()==SUMMARY['ground'][model]['all']['ground_by_mcq_00_01_10_11']
                if name!='common_v1' and group in masks and '-'in group and name=='v1':
                    addmask(rec,ids,z,idx,'ground_link',model,LINK,pa.linked_effects,miss,'point+generation',name,group,source='v1_coordinates_and_labels')
                checks.append(dict(sample=name,group=group,model=model,n=int(idx.sum()),n_items=len({keys(ids[i])[0]for i in np.where(idx)[0]}),
                        keyset=identify([ids[i]for i in np.where(idx)[0]]),joint_matrix=pack(mat.tolist()),both_fail_O=int(mat[:2,:2].sum()),
                        both_gain=int(mat[1,1]),MCQ_lost_ground_gained=int(mat[1,2]),MCQ_held_wrong_ground_gained=int(mat[1,0])))
            addmask(rec,ids,z,chosen,'ground_link',model,LINK,pa.linked_effects,miss,'point+generation',name,'uniform_item',equal=True,source='v1_coordinates_and_labels')
        table.extend(rec)
    # IV minus QW on the same paired trials. These are changes across models, not successes.
    for j,name,chosen in [(0,'v1',all1),(0,'common_v1',keep),(1,'v2',keep)]:
        z=answers[IV][j]-answers[QW][j]
        for group,flag in {'all':all1,**pa.subgroups(ids,u,True),**partition(ids,False)}.items():
            addmask(table,ids,z,chosen&flag,'ground_model_gap','IV_minus_QW',LINK,pa.linked_effects,
                 metric='point+generation',sample=name,comparison=group,source='v1_coordinates_and_labels',diff=True)
    writecsv(D/'joint_transitions.csv',checks)
    return table
def historical(u):
    d=short();ids=list(d)
    hits=pa.vec([[d[k][a]['point_in_gt_box']for a in ARMS]for k in ids])
    bad=pa.vec([[not d[k][a]['valid_output']for a in ARMS]for k in ids])
    checks=read(PRE/'summary.json')['conditions']
    for j,a in enumerate(ARMS):
        assert hits[:,j].sum()==checks[a]['hit'] and len(ids)-bad[:,j].sum()==checks[a]['valid']
    ok=flags(u,ids,lambda r:r['keep'])
    large=read(BASE/'annotation_audit.json')['main_broad_region_items_gt_0_15']
    return pa.audit_sets(u,ids,hits,hits,np.ones(len(ids),bool),ok,'ground_orcf',QW,list(ARMS),pa.orcf,(bad,bad),'point',
                  extra=True,masks=dict(no_large8=np.array([keys(k)[0]not in large for k in ids]),
                          single_reference=flags(u,ids,lambda r:r['index']not in (190,271))),source='RTX_ground_ORCF')
def scope(u,ledger):
    rows=ledger['scope']
    ids=[r[0]for r in rows]
    assert len(set(ids))==4740 and all(r[1]==u[r[0]]['gold1']and u[r[0]]['split']=='dev'for r in rows)
    orig,updated=v1_original(u,ids),v2_label(u,ids)
    keep=flags(u,ids,lambda r:r['keep'])
    opt=np.array([r[2]for r in rows],bool);all1=np.ones(len(ids),bool)
    out=[]
    for m,j in itertools.product((QW,IV),(0,1)):
        metric=['generation','first'][j]
        labels=[[s[j]for s in r[3][m]]for r in rows]
        a,b=pa.score(labels,orig),pa.score(labels,updated)
        bad=pa.invalid(labels)
        t=pa.audit_sets(u,ids,a,b,all1,keep,'auto_scope',m,OPT,pa.scope_effects,(bad,bad),metric,extra=j==0,
                   masks={'edited_options':opt,'eligible_control':flags(u,ids,lambda r:r['eligible1'])},source='phase_B+bridge_scope')
        chk(t,SUMMARY['scope'][m][['label','first'][j]]['all'])
        out.extend(t)
    return out
def main():
    u=meta(partial=True)
    data=jsonz(A/'decisions.json.gz')
    if '--inputs' in sys.argv:validate(u,data)
    results=[*linked(u,data),*historical(u),*scope(u,data)]
    write('linked',results)
    for r in perf(results,['ground','MCQ','gap','R_O','both_V1']):
        if r['metric']!='first':print(r['experiment'],r['model'],r['n'],r['statistic'],r['estimate'],r['lo'],r['hi'])
if __name__=='__main__':main()

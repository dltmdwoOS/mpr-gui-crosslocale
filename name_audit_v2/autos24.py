"""Source errors change eligibility and grading. Replay frozen auto inputs, not the editor.

The optional reference-stratified summaries use parallel QA strings only *after* all
matching and scoring decisions. They are descriptive and not correctness or causal labels.
"""
from tables24 import *
from auto_restore import REPORT,SPLITS
from historical import MODELS,E
import sys
REP=ROOT.parent/'mpr-reproduction/data'
REPLAY=X/'evidence_replay'
def relid(r):return '::'.join(r[a]for a in ('parallel_id','source_language','gui_language'))
def localtexts(u):
    edited={}
    nonrel=Counter();serialization=[]
    matched=Counter()
    src={(v['id'],v['l']):v for v in objs(X/'keys.jsonl')}
    for r in objs(REP/'rel/localized_questions.jsonl.gz'):
        v={Q:r['original_stem'],**r['options']}
        suffix=' '+' '.join(c+': '+v[c]for c in r['option_order'])
        raw=r['question_raw']
        assert raw.startswith(r['original_stem']) and r['question']==r[Q]+raw[len(r['original_stem']):]
        if raw!=join(v):
            if pid(r)=='rel::4/google_play_6.jpg':
                assert r['source_language']=='en' and raw==(r['original_stem']+suffix).replace('B: iconAn','B:  iconAn')
                reason='two spaces before source typo iconAn'
            else:
                assert pid(r)=='ap::5/record_4.jpg' and r['source_language']in ('fr','ru') and raw==r['original_stem']+suffix
                reason='source option order CABD'
            serialization.append(dict(pair_id=relid(r),source=sha(raw),auto=sha(r['question']),issue=reason,action='preserve raw suffix'))
        else:assert raw==r['original_stem']+suffix
        w=r['original_stem'];end=len(w)
        for e in sorted(r['edits'],key=lambda a:a['start'],reverse=True):
            s,t=e['start'],e['end']
            assert e['field']==Q and 0<=s<t<=end and w[s:t]==e['text']
            w=w[:s]+e['replacement']+w[t:]
            end=s
        assert w==r[Q] and len(r['options'])==4 and sorted(r['option_order'])==list('ABCD')
        if r['source_language']==r['gui_language']:assert w==r['original_stem']
        if r['dimension']!='rel':
            nonrel[r['dimension']]+=1
            matched[r['dimension']]+=int(w!=r['original_stem'])
            continue
        k=relid(r);p,q,g=keys(k)
        assert u[k]['sha']==r['image_sha256']==src[p,g]['sha']
        assert v==src[p,q]['fields'] and u[k]['gold1']==r['gold_answer']==src[p,q]['gold']
        assert k not in edited
        edited[k]=(w,v[Q]!=w)
    assert len(edited)==13176 and sum(nonrel.values())==65844
    assert len(serialization)==18
    writecsv(D/'raw_suffix.csv',serialization)
    return edited
def golden(data,ids,field,metric):
    # Historical grid records are key, gold, generation label, generation correct, first label.
    sv=[]
    for k in ids:
        r=data[k]
        assert r[0]==field[k]['gold1'] and r[2]==(r[1]==r[0])
        sv.append(r[1 if metric=='generation' else 3] or None)
    return sv
def pred(model,arm):
    return {k:v for k,*v in objs(REPLAY/(model+'_'+arm+'.jsonl.gz'))}
def rekeytable(u,ids,labels,ok,exp,m,arms,fn,metric,source,additional=None,extra=False):
    before=pa.score(labels,v1_original(u,ids))
    after=pa.score(labels,v2_label(u,ids))
    bad=pa.invalid(labels)
    entries=pa.audit_sets(u,ids,before,after,np.ones(len(ids),bool),ok,exp,m,arms,fn,(bad,bad),metric,
             masks=additional or {},source=source,extra=extra)
    return entries,before,after,bad
def phase(u,split,m,details):
    src=jsonz(REPORT/(m+'_'+split+'.json.gz'))
    arms=src['arms'][:]
    ids=['::'.join(r[:3])for r in src['rows']]
    scores=[r[5][:]for r in src['rows']]
    eq=np.array([r[6]for r in src['rows']])==0
    ok=flags(u,ids,lambda r:r['keep'])
    extra={'eligible_control':flags(u,ids,lambda r:r['eligible1'])}
    if split=='heldout':
        other=list(objs(PROOF/(m+'_screen.jsonl.gz')))
        assert [r[0]for r in other]==ids
        for s,(_,a,b) in zip(scores,other,strict=True):s.extend([a,b])
        arms.extend(['same_family','other_family'])
        eq=np.column_stack([eq,[[not a[-1],not b[-1]]for k,a,b in other]])
        meta={r['pair_id']:r for r in lines(FOLLOW+'pairs_new.jsonl.gz')}
        extra.update({s:np.array([meta[k]['heldout_group']==s for k in ids])for s in ('pilot','excluded','noncandidate')})
        extra.update({s:flags(u,ids,lambda r:r['dep']==s)for s in ('dependent','independent')})
        extra.update(clean=np.array([not meta[k]['source_issue']for k in ids]))
    assert all(u[k]['gold1']==r[4] and u[k]['split']==SPLITS[split] for k,r in zip(ids,src['rows'],strict=True))
    all1=np.ones(len(ids),bool)
    records=[]
    study='phaseB_'+SPLITS[split]
    for j,metric in enumerate(['generation','first']):
        arr=np.asarray([[z[j]for z in row]for row in scores],dtype=object)
        tab,x,y,bad=rekeytable(u,ids,arr,ok,study,m,arms,pa.multi(arms),metric,'phase_B_and_screen_record',extra if j==0 else {},j==0)
        for flag in (all1,ok):
            z=x if flag is all1 else y
            for jj,name in enumerate(arms):
                n=flag & eq[:,jj]
                delta=z[:,jj]-z[:,0]
                details.append(dict(experiment=study,model=m,sample='v1'if flag is all1 else 'v2',metric=metric,condition=name,
                              n=int(sum(flag)),same=int(sum(n)),changes=int(sum(flag&~n)),flip_label=int(sum(n&(arr[:,jj]!=arr[:,0]))),
                              flip_correct=int(sum(n&(delta!=0))),net_same=int(delta[n].sum()),net_changed=int(delta[flag&~n].sum())))
        if not j and split=='heldout':
            lookup={r['statistic']:r for r in tab if r['sample']=='v1'and r['comparison']=='all'}
            for r in [*csvrows(E/'B2_followup.csv'),*csvrows(E/'B2_screens.csv')]:
                if r['model']!=m or r.get('subset','all')!='all':continue
                a=r['arm'];cmp='V1_'+a if a in ('same_family','other_family')else a+'_O'
                assert lookup['accuracy_'+a]['correct']==int(r['correct'])
                if a=='original':continue
                if 'subset'not in r and a=='proposed':continue
                key=lookup[cmp]
                assert np.allclose([float(r[c])for c in ('pp','lo','hi')],[key[c]for c in ('estimate','lo','hi')],atol=1e-7)
        records.extend(tab)
    return records
def split_masks(u,ids):
    return {**{s:flags(u,ids,lambda r:r['dep']==s)for s in ('dependent','independent')},
            **{s:flags(u,ids,lambda r:r['split']==s)for s in ('dev','follow')},
            'eligible_control':flags(u,ids,lambda r:r['eligible1']),
            'mismatch':flags(u,ids,lambda r:not r['diagonal']),
            'matched':flags(u,ids,lambda r:r['diagonal'])}
def by_reference(u,ids,edited,v):
    keys_={};z=defaultdict(list)
    for k in ids:
        txt,change=edited[k]
        r=u[k]
        if r['diagonal']:continue
        surface='no_ref' if not r.get(v)else 'equal_Rstem' if r[v]['R'][Q]==txt else 'other'
        for split in ['any',r['split']]:
            if split!='-':z[split+':'+(surface if change else 'unchanged')].append(k)
    for n,items in z.items():
        vert=set(items)
        keys_[n]=np.asarray([k in vert for k in ids])
    return keys_
def interact(m,ids,a,b,u,kept):
    # Two nonoverlapping sets of semantic items, independently resampled. Preserve multiplicities within a set.
    rows=[]
    for group,flag in [('full',np.ones(len(ids),bool)),('mismatch',flags(u,ids,lambda r:not r['diagonal']))]:
        for sample,mask,x in [('v1',flag,a),('common_v1',flag&kept,a),('v2',flag&kept,b),('change',flag&kept,b-a)]:
            effects=[]
            sel=[]
            for i,dep in enumerate(('dependent','independent')):
                hit=np.where(mask & flags(u,ids,lambda r:r['dep']==dep))[0]
                sel.extend([ids[j]for j in hit])
                pids=np.unique([keys(ids[j])[0]for j in hit],return_inverse=True)[1]
                cnt=np.bincount(pids)
                sums=np.bincount(pids,weights=x[hit,1]-x[hit,0])
                w=pa.weights(len(cnt),20261109+i)
                effects.append((sums.sum()/cnt.sum(),w@sums/(w@cnt)))
            pp,lo,hi=[(effects[0][0]-effects[1][0])*100,*np.percentile(100*(effects[0][1]-effects[1][1]),[2.5,97.5])]
            rows.append(dict(model=m,sample=sample,group=group,n=len(sel),dep=pa.r7(effects[0][0]*100),ind=pa.r7(effects[1][0]*100),
                          difference=pa.r7(pp),lo=pa.r7(lo),hi=pa.r7(hi),unit='pp',keyset=identify(sel)))
    return rows
def full(u,edits,details):
    table=[];interaction=[];overlap=None;vec={}
    original={r['model']:r for r in csvrows(E/'B3_REL.csv')if r['subset']=='full'}
    for m in MODELS:
        o,v=pred(m,'O'),pred(m,'V1')
        ids=sorted(o.keys()&v.keys())
        assert len(v)==13176 and len(ids)==int(original[m]['n']) and set(ids)==set(o)
        kept=flags(u,ids,lambda r:r['keep'])
        eq=np.asarray([not edits[k][1] for k in ids])
        extra=split_masks(u,ids)
        extra.update(same_text=eq,actual_edit=~eq)
        for metric in ('generation','first'):
            labels=np.asarray([golden(r,ids,u,metric)for r in [o,v]],dtype=object).T
            accum,x,y,bad=rekeytable(u,ids,labels,kept,'auto_REL',m,['O','V1'],pa.first,metric,
                     'original_6x6+fixed_auto',extra,True)
            table.extend(accum)
            if metric=='generation':
                org=original[m]
                assert [int(org[k])for k in ('O','V1')]==x.sum(0).tolist()
                assert sum(eq)==int(org['same_text'])
                pp=perf(accum,['V1_O'],'all','v1')[0]
                assert np.allclose([pp[j]for j in ('estimate','lo','hi')],[float(org[j])for j in ('pp','lo','hi')],atol=1.1e-7,rtol=0)
                vec[m]=dict(zip(ids,zip(x,y)))
                overlap=set(ids) if overlap is None else overlap&set(ids)
                interaction.extend(interact(m,ids,x,y,u,kept))
                for ver,z,flag in [('v1',x,np.ones(len(ids),bool)),('v2',y,kept)]:
                    for label,which in by_reference(u,ids,edits,ver).items():
                        addmask(table,ids,z,flag&which,'auto_REL',m,['O','V1'],pa.first,bad,sample=ver,
                          comparison=label,source='after_prediction_parallel_proxy')
            for name,z,mask in [('v1',x,np.ones(len(ids),bool)),('v2',y,kept)]:
                same=mask&eq
                delta=z[:,1]-z[:,0]
                details.append(dict(experiment='auto_REL',model=m,sample=name,metric=metric,condition='V1',n=int(sum(mask)),
                     same=int(sum(same)),changes=int(sum(mask&~same)),flip_label=int(sum(same&(labels[:,1]!=labels[:,0]))),
                     flip_correct=int(sum(same&(delta!=0))),net_same=int(delta[same].sum()),net_changed=int(delta[mask&~same].sum())))
    writecsv(D/'dependency_interaction.csv',interaction)
    for label,keys0 in [('matched_and_mismatch',sorted(overlap)),('mismatch',[k for k in sorted(overlap)if not u[k]['diagonal']])]:
        assert len(keys0)==(11676 if label.startswith('matched')else 10947)
        keep=flags(u,keys0,lambda r:r['keep'])
        all1=np.ones(len(keys0),bool)
        x=np.asarray([[vec[m][k]for k in keys0]for m in MODELS])
        extra={**split_masks(u,keys0)}
        for i,m in enumerate([*MODELS,'equal_model_mean']):
            y=x[i] if i<len(MODELS)else np.mean(x,axis=0)
            # An average over solvers is not a binary label. Do not report a pooled hit count.
            tab=pa.audit_sets(u,keys0,y[:,0,:],y[:,1,:],all1,keep,'auto_seven_'+label,m,['O','V1'],pa.first,
                  extra=True,masks=extra,source='seven_way_intersection')
            if m=='equal_model_mean':
                for r in tab:
                    for key in ('wins','losses','correct'):r.pop(key,None)
            table.extend(tab)
    return table
def allcap(u):
    def key(r):return '::'.join(r[t]for t in ['parallel_id','question_language','gui_language'])
    pre={key(r):r for r in gzread(REP/'rel/original.csv.gz')}
    aft={key(r):r for r in gzread(REP/'rel/aligned.csv.gz')}
    assert pre.keys()==aft.keys()and len(pre)==79020
    ids=sorted(pre);n=len(ids)
    k1=np.asarray([pre[k]['gold']for k in ids])
    k2=np.asarray([u[k]['gold2'] if k in u else pre[k]['gold']for k in ids])
    assert all((pre[k]['gold']==aft[k]['gold']and (k not in u or u[k]['gold1']==pre[k]['gold'])) for k in ids)
    keep=np.array([u[k]['keep']if k in u else True for k in ids])
    table=[]
    for metric,c in [('generation','prediction'),('first','scored')]:
        raw=np.asarray([[t[k][c] or None for t in [pre,aft]]for k in ids],object)
        x,y,bad=pa.score(raw,k1),pa.score(raw,k2),pa.invalid(raw)
        for group,mask in {'all':np.ones(n,bool),'REL':np.asarray([k in u for k in ids]),
                           'other_five':np.asarray([k not in u for k in ids])}.items():
            for name,z,flag,diff in [('v1',x,mask,False),('v2',y,keep&mask,False),('common_v1',x,keep&mask,False),
                                     ('common_v2',y,keep&mask,False),('change',y-x,keep&mask,True)]:
                addmask(table,ids,z,flag,'capability',QW,['O','V1'],pa.first,None if diff else bad,metric,
                                  name,group,source='6x6_REL_only_correction',diff=diff)
        if metric=='generation':assert x.sum(0).tolist()==[66057,65940]
    return table
def main():
    from compile24 import universe,output
    u=universe(not (output()/'counts.json').exists())
    details=[]
    edits=localtexts(u)
    print(now(),'79,020 frozen source stitches pass',flush=True)
    r=full(u,edits,details)
    for t in perf(r,{'V1_O'}):
        if t['metric']=='generation'and t['experiment']=='auto_REL':print(t['model'],t['n'],t['estimate'],t['lo'],t['hi'],flush=True)
    write('auto',r)
    p=[]
    for m,split in itertools.product((QW,IV),SPLITS):
        p.extend(phase(u,split,m,details))
    write('controls_auto',p)
    writecsv(D/'unchanged.csv',details)
    write('capability',allcap(u))
    print(now(),'frozen autos done')
if __name__=='__main__':main()

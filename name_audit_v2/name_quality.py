"""Original and corrected agreement with parallel names. Neither is human screen verification."""
from labse_reference import *
from retrieval_review import gettrace,hashed
from historical import arc,E
from build import kinds
from topup import FINAL
def similarity_bank(trial=False):
    p=STORE/('initial.npz'if trial else 'full.npz')
    if not p.exists():return prepare(trial)
    meta=read(p.with_suffix('.json'))
    assert meta['model']==MODEL and meta['sha']==filehash(p) and meta['code']==filehash(N/'labse_reference.py')
    with np.load(p,allow_pickle=False) as z:return dict(zip(z['text'].tolist(),z['matrix'],strict=True))

def descriptive(trial=False):
    bank=similarity_bank(trial)
    m1,m2,old,new=translations(trial)
    ocr={k:set(nor(x)for x in t)for k,t in gettrace()['images'].items()}
    prior=arc.js(FOUR+'mapping_audit_affected_pairs.json')
    prev=set(prior['mapping_error']+prior['uncertain'])
    flagged={s['pair_id']for s in lines(EXP+'T_gemma_conditions.jsonl.gz')if not s['eligible_without_source_adjudication']}
    counts=defaultdict(Counter);rows=[];ledger=[];target=defaultdict(set)
    allrows=universe(trial);calibration=Counter()
    hist={(s['pair_id'],s['field'],s['ref_id']):s for s in firstrows()if s['split']!='pilot'}
    assert len(hist)==44425
    sites=0
    for k,z in sorted(allrows.items()):
        if not z['v1']or 'T'not in z['v1']:continue
        p,q,g=keys(k);split=z['split']
        assert split in ('dev','follow')
        labels=ocr[hashed([z['sha'],g])]
        for vn,ms,tr in [(1,m1,old),(2,m2,new)]:
            if vn==2 and trial:continue
            version='v'+str(vn)
            arm=z[version]
            m=ms[z['index']]
            d=tr.get(k,{})
            if d is None:
                assert arm['T']is None and not z['primary2']
                continue
            assert render(m,q,tr=d)==rejoin(m,q,tr=d)==arm['T']
            assert render(m,q,g)==arm['R']
            selected=z['primary'+str(vn)]
            sample=[version]if selected else []
            if z['primary1']and z['primary2']and not trial:sample.append('common_'+version)
            shape,answer=kinds(arm['R'],arm['T'],z['gold'+str(vn)])
            info=[]
            for f in F:
                local={s['ref_id']:s['text'] for s in m['spans'][g][f]}
                for slot in m['spans'][q][f]:
                    ref=slot['ref_id']
                    a=slot['text'];b=local[ref];t=d[a]
                    assert m['fields'][q][f][slot['start']:slot['end']]==a
                    assert b in arm['R'][f] and t in arm['T'][f]
                    level=match(t,b)
                    sim=round(float(bank[t]@bank[b]),4)
                    if vn==1:
                        sites+=1
                        orig=hist[k,f,ref]
                        assert (a,b,t,level)==tuple(orig[x]for x in ('source_text','screen_text','translation','match'))
                        if 'sim_T_screen'in orig:
                            assert abs(sim-orig['sim_T_screen'])<=.000101 and ((sim>=.7)==(orig['sim_T_screen']>=.7))
                            calibration['n']+=1
                            calibration['different']+=sim!=orig['sim_T_screen']
                    location='stem' if f==Q else 'options'
                    inr=int(nor(b)in labels);int_=int(nor(t)in labels)
                    info.append((level,sim,inr,int_))
                    ledger.append(dict(pair=k,version=version,field=f,ref=ref,match=level,cos_T_parallel=sim,
                             hash_source=sha(a)[:20],hash_parallel=sha(b)[:20],hash_translation=sha(t)[:20],ocr_R=inr,ocr_T=int_,
                             source_precedes_z=int(slot['start']),included=int(selected)))
                    for s in sample:
                        target[s,split].add((p,g,f,ref,z['sha']))
                        for group in ('all',g):
                            for a_,ok in [('R',inr),('T',int_)]:
                                counts[split,s,group,location,a_].update(n=1,in_field=1,ocr=ok,exact=int(level=='exact'),
                                             normalized=int(level=='normalized'),different=int(level=='different'),
                                             sub2_names=int(level=='different' and sim>=.7))
            diff=[s for s in info if s[0]=='different']
            rows.append(dict(pair=k,version=version,split=split,primary=int(selected),sites=len(info),different=len(diff),
                      high=int(bool(diff) and all(r[1]>=.7 for r in diff)),old_audit=int(k not in prev),
                      old_source=int(k not in flagged),shape='opts'if shape=='options'else shape,answer=answer,
                      availability_R=int(bool(info)and all(v[2] for v in info)),
                      availability_T=int(bool(info)and all(v[3] for v in info)),
                      more_R=int(sum(v[2]-v[3]for v in info)>0),more_T=int(sum(v[2]-v[3]for v in info)<0)))
    assert sites==len(hist) and calibration['n']==21420 and len(target['v1','dev'])==4284
    for t in csvrows(E/'A1_OCR.csv'):
        x=counts['dev','v1',t['gui'],t['field'],t['condition']]
        assert all(x[c]==int(t[c]) for c in ('n','in_field','ocr'))
    dest=STORE if trial else D
    writecsv(dest/'ocr_names.csv',[dict(split=z,sample=s,gui=g,field=f,arm=a,**v,coverage=round(100*v['ocr']/v['n'],4))
                         for (z,s,g,f,a),v in sorted(counts.items())])
    gzrows(dest/'name_spans.csv.gz',ledger)
    gzrows(dest/'name_keys.csv.gz',rows)
    gzrows(dest/'widget_index.csv.gz',(dict(sample=s,split=t,item=p,gui=g,field=f,ref=r,image_hash=h)for (s,t),v in sorted(target.items())
                                      if not s.startswith('common')for p,g,f,r,h in sorted(v)))
    print(now(),'v1 OCR verified',sites,calibration,'widgets',{k:len(v)for k,v in target.items()})

def masks(r):
    p,q,g=keys(r['pair'])
    a={'primary_full','T_R_'+r['shape'],'answer_'+r['answer']}
    for col,label in [('high','sub2_meaning_preserved'),('old_audit','audited_drop_error_uncertain'),
          ('old_source','sens_drop_source_issue_pairs'),('more_R','more_R_in_OCR'),('more_T','more_T_in_OCR'),
          ('availability_R','R_all_in_OCR'),('availability_T','T_all_in_OCR')]:
        if int(r[col]):a.add(label)
    a.update('drop_'+l for l in set(L)-{q,g})
    return a
def cohorts(trial=False):
    out=defaultdict(set)
    for r in gzread((STORE if trial else D)/'name_keys.csv.gz'):
        if int(r['primary']):
            for m in masks(r):
                out[r['version'],r['split'],m].add(r['pair'])
    return out
def historical_check(trial=False):
    from history_stats import records,MODELS
    groups=cohorts(trial)
    u=meta(True)
    tab=[]
    for m in MODELS:
        hist=records(m)['expa']
        old=defaultdict(dict)
        for row in csvrows(E/'A1_OTR.csv'):
            if row['model']==m:old[row['subset']][row['contrast'].replace('_minus_','_')]=row
        for kind,vals in old.items():
            ids=sorted(groups['v1','dev',kind]);labels=[hist[k][0]for k in ids]
            z=pa.score(labels,v1_original(u,ids))
            rr=pa.data(ids,z,'v1','original_name_groups',m,list('OTR'),pa.otr,pa.invalid(labels),
                      comparison=kind,kind='otr',source='archive')
            for stat in rr:
                x=stat['statistic']
                if x not in vals:continue
                assert stat['n']==int(vals[x]['n']),(m,kind,stat['n'],vals[x])
                assert all(abs(stat[s]-float(vals[x][t]))<=1.1e-6 for s,t in [('estimate','pp'),('lo','lo'),('hi','hi')]),(m,kind,stat,vals[x])
            tab+=rr
    print('v1 sets verified',len(tab),flush=True)
    if not trial:write('history_subsets',tab)
def score(m):
    import panel_stats as ps
    groups=cohorts()
    db=ps.read_matrix()
    y=ps.trials(m)[:,0]
    u=meta(True)
    tab=[]
    for t,split,kind in [('expa','dev','otr'),('follow','follow','paired')]:
        names={k for v,s,k in groups if s==split}
        for label in sorted(names):
            ids=sorted(groups['v1',split,label]|groups['v2',split,label])
            cols=np.array([db[t][k][:2]for k in ids],dtype=object)
            old,new=np.array([k in groups['v1',split,label]for k in ids]),np.array([k in groups['v2',split,label]for k in ids])
            a=np.where(cols==None,len(y)-1,cols).astype(int)
            assert (a[new,1]<len(y)-1).all()
            x=pa.score(y[a[:,0]],v1_original(u,ids));z=pa.score(y[a[:,1]],v2_label(u,ids))
            for sample,mask,v,i in [('v1',old,x,0),('common_v1',old&new,x,0),('common_v2',old&new,z,1),('v2',new,z,1),('change',old&new,z-x,1)]:
                addmask(tab,ids,v,mask,t+'_name_groups',m,list('OTR'),pa.otr,bad=None if sample=='change'else pa.invalid(y[a[:,i]]),
                   comparison=label,sample=sample,kind=kind,source='paired_B200',diff=sample=='change')
    write('subset_'+m,tab)
if __name__=='__main__':
    if '--model'in sys.argv:score(sys.argv[-1])
    else:
        trial='--trial'in sys.argv
        descriptive(trial);historical_check(trial)

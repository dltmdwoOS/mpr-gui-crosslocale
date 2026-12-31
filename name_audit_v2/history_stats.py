"""Strict v1 replication. Separate incomplete and stitched histories from paired GPU comparisons."""
from tables24 import *
from historical import history,MODELS,arc,HIST,E
from panel_plan import ARMS
from build import stems
import sys
HISTORY=read(A/'historical.json')['models']
def h_effect(x):
    a,b,r,t=x.T
    return dict(R_T=r-t,O_drift=a-b,R_O_minus_T_O=(r-a)-(t-b))
def history_file(m):return PROOF/(m+'_archive.jsonl.gz')
def encode(m):
    # Keep archive-generated labels per actually evaluated condition, even where
    # v1 rendered-identical rows had different labels across runs.
    by=defaultdict(dict)
    charges=Counter()
    for row,example in history(m):
        t=row['kind']
        k,a=example['id'],example['arm']
        assert a not in by[t,k]
        by[t,k][a]=(example['answer'],example['first'])
        charges[t]+=1
    assert charges==dict(rel=52572-(23424 if m==MODELS[2]else 0),expa=14220,stem=18960,OT=12400)
    arrays=[]
    for (t,k),v in sorted(by.items()):
        assert set(v)==set(ARMS[t])
        arrays.append([t,k]+[list(y)for y in zip(*(v[q]for q in ARMS[t]))])
    rowsz(history_file(m),arrays)
    return records(m)
def records(m):
    by=defaultdict(dict)
    for t,k,y,z in objs(history_file(m)):
        assert k not in by[t] and len(y)==len(z)==len(ARMS[t])
        by[t][k]=[y,z]
    return by
def oldmask(u,t,k,dep=None):
    a=u[k]
    if t=='rel':return a['eligible1'] and (dep==a['dep']or dep is None)
    if t=='stem':return a['split']=='dev'
    if t=='OT':return a['split']=='follow'
    return a['split']=='dev' and a['primary1']
def suff(k):
    return set(keys(k)[1:]).issubset(L[:4])
def check_legacy(t,m,tab):
    values={r['statistic']:r for r in tab if r['comparison']=='all'}
    file={'rel':'A1_ORCF','expa':'A1_OTR','stem':'A2_factorial'}[t]
    original=[r for r in csvrows(E/(file+'.csv'))if r['model']==m and r.get('group','all6')=='all6'
                and r.get('subset','primary_full')=='primary_full']
    assert len(original)=={'rel':5,'stem':7,'expa':2}[t]
    for z in original:
        effect=z['contrast'].replace('_minus_','_')
        name={'interaction_I':'interaction','S_P':'stem_minus_options','stem_effect_S':'stem','option_effect_P':'options'}.get(effect,effect)
        x=values[name]
        assert int(z.get('n',z.get('raw',4740)))==x['n']
        for a,b in [('pp','estimate'),('lo','lo'),('hi','hi'),('holm','p_holm')]:
            if z.get(a,'')=='' or x.get(b)=='<0.0002':continue
            assert abs(float(z[a])-x[b])<1.1e-7,(t,m,name,a,z[a],x[b])
    return len(original)
def arch_digest(tab,model,what):
    for r in tab:
        if r['comparison']=='all' and r['statistic']in what:
            yield dict(model=model,metric=r['metric'],exp=r['experiment'],n=r['n'],result=r['statistic'],pp=r['estimate'],lo=r['lo'],hi=r['hi'],rows=r['keyset'])
def audit(u,m,rec,md,tall,verify):
    results=[]
    count=0
    partial=m==MODELS[2]
    for (t,dep,algorithm,kind,suffix)in [('rel','dependent',pa.orcf,'orcf','D'),('rel','independent',pa.orcf,'orcf','I'),
           ('expa',None,pa.otr,'otr',''),('stem',None,pa.stem,'stem',''),('OT',None,lambda x:{'T_O':x[:,1]-x[:,0]},'paired','')]:
        suffix+=('_frja_only' if partial and t=='rel' else '')
        ids=sorted(k for k in rec[t] if oldmask(u,t,k,dep))
        assert len(ids)==dict(rel=(5346 if dep=='dependent'else 1076) if partial else (8922 if dep=='dependent'else 1792),
                                 expa=4736,stem=4740,OT=6200)[t],(m,t,dep,len(ids))
        labels=[rec[t][k][md]for k in ids]
        if md and all(y is None for x in labels for y in x):continue
        x=pa.score(labels,v1_original(u,ids))
        bad=pa.invalid(labels)
        metric=['generation','first_label'][md]
        prefix=t+('_'+suffix.strip('_')if suffix else '')
        res=pa.data(ids,x,'v1',prefix,m,ARMS[t],algorithm,bad,metric,kind,source='historical_original')
        results+=res
        if verify and md==0:
            if t in ('expa','stem')or(t=='rel' and not partial and dep=='dependent'):
                count+=check_legacy(t,m,res)
            if t=='rel'and not partial and dep=='independent':
                val=HISTORY[m]['independent_historical']
                r=res[0]
                assert np.allclose([r['estimate'],r['lo'],r['hi']],[val['est_pp'],val['lo'],val['hi']],rtol=0,atol=1.1e-7)
                count+=1
        if t!='OT' and not md:
            local=np.array([suff(k)for k in ids])
            screens=np.array([keys(k)[2]!='th'for k in ids])
            both=np.array(['th'not in keys(k)[1:]for k in ids])
            masks=dict(old4=local,no_thai=both,no_thai_screen=screens,review_keep=flags(u,ids,lambda a:a['keep']))
            if t=='expa':masks['symmetric']=flags(u,ids,lambda a:not a['dup1'])
            for label,flag in masks.items():
                addmask(results,ids,x,flag,prefix,m,ARMS[t],algorithm,bad,metric,'v1',label,kind=kind,source='historical_original')
        if t=='OT':
            c=flags(u,ids,lambda r:r['keep'])
            y=pa.score(labels,v2_label(u,ids))
            for label,scores in [('common_v1',x),('common_v2',y)]:
                addmask(results,ids,scores,c,prefix,m,ARMS[t],algorithm,bad,metric,label,'relabel_only',
                        source='historical_original')
    ids=sorted(k for k in rec['OT']if k in rec['rel']and u[k]['primary1'])
    v=HISTORY[m]['held']
    assert len(ids)==v['n']==(2499 if partial else 4174)
    labels=[[rec[t][k][md][j]for t,j in [('rel',0),('OT',0),('rel',1),('OT',1)]]for k in ids]
    if md and all(y is None for x in labels for y in x):return results,count
    x=pa.score(labels,v1_original(u,ids))
    for eq in [False,True]:
        z=pa.data(ids,x,'v1','joined_follow'+('_frja_only'if partial else ''),m,['O_rel','O_OT','R','T'],h_effect,
                pa.invalid(labels),metric,'paired',equal=eq,source='historical_cross_run')
        if not md:
            for k,vals in v['item'if eq else 'pair'].items():
                row=next(r for r in z if r['statistic']==k)
                assert np.allclose(vals,[row[c]for c in ('estimate','lo','hi')],atol=1.1e-7,rtol=0)
                count+=1
        results+=z
    corr=int(sum(x[:,0]==x[:,1]))
    ans=sum(r[0]==r[1]for r in labels)
    if not md:assert(corr,ans)==(v['O_same_correct'],v['O_same_label'])
    tall.append(dict(model=m,metric=metric,n=len(ids),matched_correct=corr,matched_label=ans,
                     primary_keys=identify(ids),legacy_missing=4174-len(ids),contrasts_verified=count))
    return results,count
def check_retry(u,m,rec,original):
    # The extension exports only delta requests for the new language block except IV2.5.
    full=m==MODELS[4]
    eligible=sorted(k for k in rec['expa'] if full or not suff(k))
    subs={i for i in eligible if original[i]!=u[i]['v1']['T']}
    path='analysis_6lang_20261116/derived_inputs/'+m+'_retry_Tretry_only.jsonl'
    rows=list(lines(path))
    assert len(rows)==len(subs)==(262 if full else 148)
    lab={}
    for x in rows:
        k=x['pair_id']
        assert k in subs and k not in lab and x['condition']=='T_retry'
        assert join(original[k])in x['rendered_prompt'] and x['gold_answer']==u[k]['gold1']
        assert (x['parsed_generated_label']==u[k]['gold1'])==x['generation_correct']
        lab[k]=[x['parsed_generated_label'],x['scored_predicted_label']]
    rowsz(PROOF/(m+'_retry.jsonl.gz'),([k,*v]for k,v in sorted(lab.items())))
    return len(lab)
def retry(u,m,rec):
    extra={k:r for k,*r in objs(PROOF/(m+'_retry.jsonl.gz'))}
    ids=sorted(k for k in rec['expa']if u[k]['primary1'] and (m==MODELS[4] or not suff(k)))
    rows=[]
    for md,metric in enumerate(['generation','first_label']):
        vals=[]
        for k in ids:
            o,t,r=rec['expa'][k][md]
            vals.append([o,t,r,extra[k][md]if k in extra else t])
        if md and all(y is None for x in vals for y in x):continue
        x=pa.score(vals,v1_original(u,ids))
        rows+=pa.data(ids,x,'v1','OTR_retry'+(''if m==MODELS[4]else '_frja_only'),m,
                       ['O','T','R','T_retry'],retry_diff,pa.invalid(vals),metric,equal=True,source='historical_retry')
    return rows
def retry_diff(x):
    o,t,r,z=x.T
    return dict(R_T=r-t,retry_T=z-t,R_retry=r-z)
def early(u):
    legacy=[]
    files=[]
    for model,kind in [('qwen2_5_vl_7b_batch32','rel'),('qwen2_5_vl_7b','rel'),('internvl2_5_8b','rel'),
                       ('qwen3','stem'),('internvl35','stem')]:
        d=M.parent/'results'
        f=(d/'full'/model/'results.jsonl.gz')if kind=='rel'else (d/'rstem_ropts_20261110'/model/'raw/predictions.jsonl.gz')
        vals=defaultdict(dict)
        variant=ARMS[kind]
        src={}
        b=set()
        for r in objs(f):
            k=r['pair_id']
            a=r['condition']
            assert k in u and suff(k) and a not in vals[k] and a in variant
            val=u[k]['v1']
            target=stems(val)[a] if kind=='stem' else val[a]
            if r.get('status')=='pending':
                assert model=='qwen2_5_vl_7b' and fields(r)==target and r.get('generation_correct')is None
                continue
            assert join(target)in r['rendered_prompt'] and u[k]['gold1']==r['gold_answer'],(model,k,a)
            assert bool(r['generation_correct'])==(u[k]['gold1']==r['parsed_generated_label'])
            key=r.get('prediction_source_input_id') or r['input_id']
            entry=(u[k]['sha'],join(target),r['parsed_generated_label'])
            assert src.setdefault(key,entry)==entry
            if kind=='rel':
                assert fields(r)==target and r['image_path'].endswith(u[k]['asset'])
            b.add(r.get('batch_id'))
            vals[k][a]=[r['parsed_generated_label'],r['scored_predicted_label']]
        ids=sorted(k for k in vals if set(vals[k])==set(variant))
        nrows=sum(map(len,vals.values()))
        complete=model!='qwen2_5_vl_7b'
        if complete:assert len(ids)*4==nrows==(23424 if kind=='rel' else 7584)
        else:assert nrows==2428
        files.append(dict(model=model,kind=kind,sha=filehash(f),path=str(f.relative_to(ROOT)),cases=len(ids),rows=nrows,
                   physical=len(src),batch_ids=len(b),complete=complete))
        rowsz(PROOF/('early_'+model+'.jsonl.gz'),([k,v]for k,v in sorted(vals.items())))
    writecsv(D/'early_history.csv',files)
def early_stats(u):
    out=[]
    for r in csvrows(D/'early_history.csv'):
        m=r['model']
        kind=r['kind']
        vals=dict(objs(PROOF/('early_'+m+'.jsonl.gz')))
        complete=r['complete']=='True'
        variants=ARMS[kind]
        for cat in (['dependent','independent']if kind=='rel'else ['dev']):
            sub=sorted(k for k in vals if set(vals[k])==set(variants) and oldmask(u,kind,k,cat))
            if not sub:continue
            if complete:assert len(sub)==dict(dependent=3576,independent=716,dev=1896)[cat]
            for md,metric in enumerate(['generation','first_label']):
                labels=[[vals[k][a][md]for a in variants]for k in sub]
                if md and all(y is None for x in labels for y in x):continue
                x=pa.score(labels,v1_original(u,sub))
                res=pa.data(sub,x,'v1','initial_4lang_'+kind+'_'+cat+('_partial' if not complete else ''),
                     m,variants,pa.orcf if kind=='rel'else pa.stem,pa.invalid(labels),metric,kind='orcf'if kind=='rel'else 'stem',
                     source='early_archive' if complete else 'early_incomplete')
                out+=res
    return out
def main(portable):
    u=meta(True)
    if not portable:
        from retry24 import archive_side
        from compile24 import rejoin
        _,_,_,words=archive_side()
        ms={pid(x):x for x in objs(X/'map1')}
        orig={k:rejoin(ms[keys(k)[0]],keys(k)[1],tr=v)for k,v in words.items()}
        early(u)
    tally=[]
    res=early_stats(u)
    for m in MODELS:
        db=records(m) if portable else encode(m)
        if not portable:check_retry(u,m,db,orig)
        for md in [0,1]:
            a,ok=audit(u,m,db,md,tally,True)
            res+=a
            print(now(),m,md,len(a),ok,flush=True)
        res+=retry(u,m,db)
    write('history',res)
    writecsv(D/'cross_run.csv',tally)
    print(now(),len(res),'legacy rows')
if __name__=='__main__':main('--replay'in sys.argv)

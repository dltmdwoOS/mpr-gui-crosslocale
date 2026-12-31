"""Exploratory tests fixed in SENSITIVITY_KO.md while the paired 2.4.1 panels were still pending.
Operates on the portable letter records only. Never writes labels, inputs or selection flags.
"""
from collections import Counter,defaultdict
from functools import lru_cache
from pathlib import Path
import csv,hashlib,json,gzip,sys
import numpy as np

N=Path(__file__).resolve().parent
P=N/'reviewed/predictions'
D=N/'reviewed/tables'
MODELS=('qwen3_vl_8b','qwen3_vl_4b','internvl35_8b','internvl35_4b','internvl25_8b','uitars_15_7b','minicpm_v45')
U={}
@lru_cache(maxsize=6)
def draws(n,seed):
    rng=np.random.default_rng(seed)
    out=np.empty((10000,n),float)
    for s in range(0,10000,250):
        i=rng.integers(0,n,(250,n))+n*np.arange(250)[:,None]
        out[s:s+250]=np.bincount(i.ravel(),minlength=n*250).reshape(250,n)
    return out
def read(path):
    with gzip.open(path,'rt',encoding='utf-8')as f:yield from map(json.loads,f)
def save(path,rows):
    if not rows:return
    with path.open('w',encoding='utf-8',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def r(x):return round(float(x),7)
def tag(ids):return hashlib.sha256(json.dumps(sorted(ids),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def item(k):return k.rsplit('::',2)[0]
@lru_cache(maxsize=1)
def review_list():
    with (N/'reviewed/primary/review_pending.csv').open(encoding='utf8',newline='')as f:
        rows=list(csv.DictReader(f))
    assert Counter(t['kind']for t in rows)==dict(open=423,text_ambiguity=21,mapping_missing=3,excluded=6)
    return {(t['parallel_id'],t['locale'])for t in rows},{t['parallel_id']for t in rows}
def list_masks(keys,flag):
    pairs,items=review_list()
    parts=[key.rsplit('::',2)for key in keys]
    clean=np.array([(k,a)not in pairs and(k,b)not in pairs for k,a,b in parts])
    complete=np.array([k not in items for k,_,_ in parts])
    assert not (clean & flag).any()and not (complete & ~clean).any()
    revised={item(k) for k,x in U.items() if x['keep'] and x['gold1']!=x['gold2']}
    assert revised=={'rel::6/sport_10.jpg','rel::5/camera_10.jpg','rel::3/homescreen_6.jpg',
                     'rel::6/sport_1.jpg','rel::3/music_2.jpg'}
    initial=np.array([k not in revised for k,_,_ in parts])
    return [('clear_list_pair',clean),('clear_list_item',complete),('without_rekey_item',initial),
            ('clear_list_original_key',complete&initial)]
def summarize(ids,v,equal=False,order=0):
    assert len(ids)==len(v)==len(set(ids))
    _,idx=np.unique([item(k)for k in ids],return_inverse=True)
    total=np.bincount(idx,weights=v)
    count=np.bincount(idx)
    if equal:total=total/count;count=np.ones_like(count)
    seed=(20261113 if equal else 20261109)+order
    w=draws(len(count),seed)
    return total.sum()/count.sum()*100,100*(w@total)/(w@count),len(count)
def tolerance(m,trial,stat,keys,labels,coef,out):
    """Minimum and maximum are over ONE common answer per direction for all arms."""
    assert all(k.rsplit('::',2)[-2]!=k.rsplit('::',1)[-1]for k in keys)
    flag=np.array([U[k]['pending']for k in keys],bool)
    fixed=np.array([U[k]['gold2']for k in keys])
    a=np.asarray(labels,object)
    c=np.asarray(coef,float)
    assert c.sum()==0
    v=(a==fixed[:,None])@c
    possible=np.stack([(a==x)@c for x in 'ABCD'],axis=1)
    assert np.all(np.any(possible==v[:,None],axis=1))
    lo=v.copy();hi=v.copy()
    lo[flag]=possible[flag].min(1);hi[flag]=possible[flag].max(1)
    assert (lo<=v).all()and(hi>=v).all()
    group=Counter(map(item,keys))
    open_ids={item(k)for k,b in zip(keys,flag)if b}
    full=np.array([group[item(k)]==30 for k in keys])
    closed=np.array([item(k)not in open_ids for k in keys])
    masks=[('all',np.ones_like(flag)),('clear_pair',~flag),('clear_item',closed),
                      ('all_30',full),('clear_all_30',full&closed)]
    if '--partial' not in sys.argv:masks.extend(list_masks(keys,flag))
    for what,mask in masks:
        if not mask.any():continue
        ids=np.asarray(keys)[mask].tolist()
        for eq in [False,True]:
            score,draw,n=summarize(ids,v[mask],eq)
            l,u=np.quantile(draw,[.025,.975])
            freq=Counter(map(item,ids))
            weights=np.array([1/freq[item(k)] if eq else 1. for k in ids])
            lower=100*np.average(lo[mask],weights=weights)
            upper=100*np.average(hi[mask],weights=weights)
            assert lower-1e-7<=score<=upper+1e-7
            out.append(dict(experiment=trial,model=m,contrast=stat,subset=what,weight='item'if eq else 'pair',
                 n=len(ids),items=n,pending=int(sum(flag[mask])),possible_flips=int(sum(hi[mask]!=lo[mask])),
                 estimate=r(score),lo=r(l),hi=r(u),arbitrary_key_min=r(lower),arbitrary_key_max=r(upper),keys=tag(ids)))
def difference(m,name,stage,x,y,log):
    left,lv=x;right,rv=y
    assert set(map(item,left)).isdisjoint(map(item,right))
    for eq in (False,True):
        a,ax,n=summarize(left,lv,eq)
        b,bx,t=summarize(right,rv,eq,1)
        dist=ax-bx
        lo,hi=np.quantile(dist,[.025,.975])
        smaller=min(sum(dist>=-1e-10),sum(dist<=1e-10))
        p=min(1.,2*(1+smaller)/10001)
        log.append(dict(experiment=name,model=m,sample=stage,weighting='item'if eq else'pair',n1=len(lv),n2=len(rv),
                        items1=n,items2=t,left=r(a),right=r(b),delta=r(a-b),lo=r(lo),hi=r(hi),p=p,p_holm='',
                        keys1=tag(left),keys2=tag(right)))
def fresh(m,slots,bounds,did):
    pred=[]
    for j,label,*_ in read(P/(m+'_panel.jsonl.gz')):
        assert len(pred)==j
        pred.append(label)
    def cases(t,k):
        if t=='main' or t=='follow':return U[k]['primary1'],U[k]['primary2']
        if t=='stem':return True,U[k]['keep']
        return U[k]['eligible1'],U[k]['eligible2']
    def subset(t,k):
        if t in ('D','I'):return U[k]['dep'][:1].upper()==t
        return True
    effects={}
    for study,kind,jobs in [('D','rel',[('R_O',1,0),('C_O',2,0)]),('I','rel',[('R_O',1,0),('C_O',2,0)]),
           ('main','expa',[('R_T',2,1)]),('follow','follow',[('R_T',2,1)]),
           ('stem','stem',[('Rstem_O',1,0),('Ropts_O',2,0)])]:
        for stat,i,j in jobs:
            for stage in ('v1','common_v1','common_v2','v2'):
                actual=0 if stage.endswith('1')else 1
                keys=[];preds=[]
                for k,cols in slots[kind].items():
                    if not subset(study,k):continue
                    both=cases(study,k)
                    if stage.startswith('common')and not all(both)or not both[actual]:continue
                    s=cols[actual]
                    keys.append(k)
                    preds.append([pred[s[i]],pred[s[j]]])
                if stage=='v2':tolerance(m,study,stat,keys,preds,[1,-1],bounds)
                g=[U[k]['gold'+str(actual+1)]for k in keys]
                v=[int(left==key)-int(right==key)for (left,right),key in zip(preds,g,strict=True)]
                effects[study,stat,stage]=(keys,v)
    for a,b,s in [('D','I','R_O'),('D','I','C_O'),('main','follow','R_T')]:
        for z in ('v1','common_v1','common_v2','v2'):
            l=effects[a,s,z];b0=effects[b,s,z]
            difference(m,a+'-minus-'+b+'_'+s,z,l,b0,did)
def run():
    partial='--partial'in sys.argv
    dest=N/'work/v24/partial' if partial else D
    index=dest if partial else P
    U.update({z['id']:z for z in read(index/'inclusion.jsonl.gz')})
    assert len(U)==13176
    out=[];did=[]
    bb=defaultdict(dict)
    for m,k,g,a,b in read(P/'automatic.jsonl.gz'):
        if a and not U[k]['diagonal'] and U[k]['keep']:bb[m][k]=[b[0],a[0]]
    for m,v in bb.items():tolerance(m,'auto_mismatch','V1_O',list(v),list(v.values()),[1,-1],out)
    if not partial:
        slots=defaultdict(dict)
        for k,t,v,_ in read(P/'slots.jsonl.gz'):
            assert k not in slots[t]
            slots[t][k]=v
        for m in MODELS:
            if m in [MODELS[0],MODELS[3]]:
                src=P/(m+'_bridge24.jsonl.gz')
                if src.exists()or '--available'not in sys.argv:
                    seq={z['id']:z['v']['post'][0]for z in read(src) if z['primary2']}
                    for stat,coef in [('RR_TT',[0,1,0,0,-1]),('stem',[0,.5,.5,-.5,-.5]),('options',[0,.5,-.5,.5,-.5]),
                                      ('interaction',[0,1,-1,-1,1]),('stem_minus_options',[0,0,1,-1,0])]:
                        tolerance(m,'bridge24',stat,list(seq),list(seq.values()),coef,out)
            if '--available'in sys.argv and not (P/(m+'_panel.jsonl.gz')).exists():continue
            fresh(m,slots,out,did)
            print(m,len(out),len(did),flush=True)
        families=defaultdict(list)
        for e in did:families[e['weighting'],e['sample']].append(e)
        for block in families.values():
            if len(block)!=21:
                assert '--available'in sys.argv
                continue
            old=0
            for rank,t in enumerate(sorted(block,key=lambda z:z['p'])):
                old=max(old,min(1,(len(block)-rank)*t['p']))
                t['p_holm']=r(old)
        for e in did:e['p']=r(e['p'])
    save(dest/'pending_bounds.csv',out)
    save(dest/'group_contrasts.csv',did)
    print('stress',len(out),len(did))
if __name__=='__main__':run()

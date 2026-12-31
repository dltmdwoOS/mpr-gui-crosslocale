"""Cluster inference on aligned outcomes only. Positive transitions require a true binary contrast."""
from base import *
import numpy as np
from functools import lru_cache
from followup_rel_4lang.method_dev.rel_bridge.estimates import source_effects,scope_effects,linked_effects
def orcf(x):
    o,r,c,f=x.T
    return dict(R_O=r-o,C_O=c-o,F_C=f-c,F_R=f-r,interaction=f-c-r+o)
def otr(x):
    o,t,r=x.T
    return dict(T_O=t-o,R_T=r-t,R_O=r-o)
def stem(x):
    o,s,p,r=x.T
    return dict(R_O=r-o,Rstem_O=s-o,Ropts_O=p-o,stem=(s-o+r-p)/2,options=(p-o+r-s)/2,
                interaction=r-s-p+o,stem_minus_options=s-p)
def first(x):
    return dict(V1_O=x[:,1]-x[:,0])
def multi(arms):
    def effects(x):
        o,v=x.T[:2]
        return {**{a+'_O':y-o for a,y in zip(arms[1:],x.T[1:])},
                **{'V1_'+a:v-y for a,y in zip(arms[2:],x.T[2:])}}
    return effects
def vec(c):return np.asarray(c,dtype=np.int32)
def gold(u,ids,t):return np.asarray([u[k][t] for k in ids])
def score(a,keys):return (np.asarray(a,dtype=object)==np.asarray(keys)[:,None]).astype(np.int32)
def invalid(a):return np.equal(np.array(a,dtype=object),None)
def r7(a):return round(float(a),7)
@lru_cache(maxsize=4)
def weights(n,seed):
    # Matrix of the multiplicities from the exact NumPy integer draw schedule.
    rng=np.random.default_rng(seed)
    w=np.empty((10000,n),dtype=float)
    for j in range(0,10000,200):
        idx=rng.integers(0,n,(200,n))+np.arange(200)[:,None]*n
        w[j:j+200]=np.bincount(idx.ravel(),minlength=n*200).reshape(200,n)
    return w
def cluster(pid_list,values,seed=20261109,equal=False,kind='paired'):
    _,ix=np.unique(pid_list,return_inverse=True)
    n=np.bincount(ix)
    x=np.stack(list(values.values()),axis=1)
    assert x.shape==(len(ix),len(values)) and np.isfinite(x).all()
    sums=np.zeros((len(n),x.shape[1]))
    np.add.at(sums,ix,x)
    if equal:sums/=n[:,None];n=np.ones(len(n))
    w=weights(len(n),seed)
    obs=sums.sum(0)/sum(n)
    dist=(w@sums)/(w@n)[:,None]
    if kind=='orcf':
        lo,hi=np.sort(dist,axis=0)[[249,9749]]
    else:
        lo,hi=np.percentile(dist,[2.5,97.5],axis=0)
    plus=0 if kind=='stem' else 1
    zz=np.round(dist,12)
    p=np.minimum(1,2*(np.minimum((zz<=0).sum(0),(zz>=0).sum(0))+plus)/(len(dist)+plus))
    groups={'orcf':['R_O','C_O','F_C','F_R'],'otr':['T_O','R_T'],'stem':['stem','options','interaction']}.get(kind,[])
    adj={}
    running=0
    for j,k in enumerate(sorted(groups,key=lambda v:p[list(values).index(v)])):
        running=max(running,min(1,(len(groups)-j)*p[list(values).index(k)]))
        adj[k]=r7(running) if running else '<0.0002'
    return {k:dict(estimate=r7(100*obs[i]),lo=r7(100*lo[i]),hi=r7(100*hi[i]),seed=seed,
                   p=(r7(p[i]) or '<0.0002') if k in groups else '',p_holm=adj.get(k,'')) for i,k in enumerate(values)}
COLS='experiment model metric sample comparison weighting n items directions statistic unit estimate lo hi seed p p_holm wins losses correct unparsed keyset source'.split()
def save_table(p,rows):writecsv(p,rows,keys=COLS)
def data(ids,x,sample,experiment,model,arms,effects,bad=None,metric='generation',kind='paired',
         comparison='all',equal=None,source='replay',diff=False):
    if not ids:return []
    if equal is None:equal=kind in ('otr','stem')
    seed=42 if kind=='orcf' else 20261113 if equal and kind!='stem' else 20261109
    assert x.shape==(len(ids),len(arms)) and len(set(ids))==len(ids)
    if bad is not None:assert bad.shape==x.shape
    pids=[keys(k)[0]for k in ids]
    anchor=dict(experiment=experiment,model=model,metric=metric,sample=sample,comparison=comparison,
                weighting='item' if equal else 'pair',n=len(ids),items=len(set(pids)),
                directions=len({tuple(keys(k)[1:]) for k in ids}),keyset=sha(pack(sorted(ids))),source=source)
    # All contrasts are linear. Feeding a difference matrix estimates paired changes of effects.
    values=effects(x)
    values.update({'accuracy_'+a:v for a,v in zip(arms,x.T)})
    res=cluster(pids,values,seed,equal,kind)
    if kind=='orcf' and not diff:
        res['interaction']=cluster(pids,{'interaction':values['interaction']})['interaction']
    out=[]
    for k,v in values.items():
        is_arm=k.startswith('accuracy_')
        row=dict(**anchor,statistic=k,unit='%' if is_arm and not diff else 'pp',**res[k])
        if is_arm and not diff:
            j=arms.index(k[9:])
            row['correct']=int(v.sum())
            if bad is not None:row['unparsed']=int(bad[:,j].sum())
        if (is_arm and diff or not is_arm and not diff and k not in ['interaction','gap','stem','options','stem_minus_options']) and np.isin(v,[-1,0,1]).all():
            row.update(wins=int((v>0).sum()),losses=int((v<0).sum()))
        out.append(row)
    return out
def subgroups(ids,u,extra=False):
    rows=[u[i] for i in ids]
    masks={'no_pending':np.array([not r['pending'] for r in rows])}
    if extra:
        a,b=np.array([keys(i)[1:]for i in ids]).T
        masks.update(no_thai=(a!='th')&(b!='th'),thai_screen=b=='th',thai_query=a=='th')
    return masks
def audit_sets(u,ids,x1,x2,keep,remedy,experiment,model,arms,effects,bad=None,metric='generation',kind='paired',
               extra=False,source='replay',masks=None,old_source=None):
    """Shared arrays over union of old and new rows. Never take separate arm intersections."""
    ids=np.array(ids)
    yes=np.asarray(keep,dtype=bool)
    now=np.asarray(remedy,dtype=bool)
    common=now & yes
    ret=[]
    def add(a,x,mask,comparison='all',diff=False,equal=None):
        if mask.any():
            ret.extend(data(ids[mask].tolist(),x[mask],a,experiment,model,arms,effects,
               None if bad is None or diff else bad[1 if a in ('common_v2','v2') else 0][mask],metric,kind,comparison,equal,
               old_source if old_source and a in ('v1','common_v1') else source,diff))
    add('v1',x1,yes)
    add('common_v1',x1,common)
    add('common_v2',x2,common)
    add('v2',x2,now)
    add('change',x2-x1,common,diff=True)
    for name,flag in {**subgroups(ids,u,extra),**(masks or {})}.items():
        add('v2',x2,now&flag,name)
    return ret
def joint(u,ids,a,b):
    return np.array([u[k][a] and u[k][b] for k in ids])

"""Trace common-key changes by non-overlapping types in DECOMPOSE_KO.md.
Input is portable. The unit contribution has the full common denominator, including zeros.
"""
from stress import N,D,P,MODELS,read,r,save,item,tag,summarize
from collections import Counter,defaultdict
import csv,gzip,numpy as np,json,sys

FINAL=N/'reviewed/primary'
def csvread(p):
    with gzip.open(p,'rt',newline='',encoding='utf8')as f:yield from csv.DictReader(f)
def cohorts():
    index={int(r0['patch_line']):r0['action']for r0 in csvread(FINAL/'role_index.csv.gz') if r0['patch_line']}
    assert len(index)==213
    with (FINAL/'audit.jsonl').open() as f:ledger={x['pair_id']:x for x in map(json.loads,f)}
    group={}
    for k,z in ledger.items():
        a={index[i] for i in z['patch_lines']}
        x='multiple'if len(a)>1 else next(iter(a),'none')
        if z['changes']:assert x!='none'
        group[k]=x
    u={r0['id']:r0 for r0 in read(P/'inclusion.jsonl.gz')}
    assert len(u)==len(ledger)==13176
    slots=defaultdict(dict)
    for k,t,x,_ in read(P/'slots.jsonl.gz'):
        assert k in u and k not in slots[t]
        slots[t][k]=x
    for title,table,cond,coeff,armed in [
        ('rel_D','rel',lambda z:z['eligible1'] and z['eligible2'] and z['dep']=='dependent',
         {'R_O':[-1,1,0,0],'C_O':[-1,0,1,0]},[1,2]),
        ('rel_I','rel',lambda z:z['eligible1'] and z['eligible2'] and z['dep']=='independent',
         {'R_O':[-1,1,0,0],'C_O':[-1,0,1,0]},[1,2]),
        ('expa','expa',lambda z:z['primary1'] and z['primary2'],
         {'R_T':[0,-1,1],'R_O':[-1,0,1],'T_O':[-1,1,0]},[1,2]),
        ('follow','follow',lambda z:z['primary1'] and z['primary2'],
         {'R_T':[0,-1,1],'R_O':[-1,0,1],'T_O':[-1,1,0]},[1,2]),
        ('stem','stem',lambda z:z['keep'],
         {'Rstem_O':[-1,1,0,0],'Ropts_O':[-1,0,1,0]},[1,2])]:
        k=sorted(j for j in slots[table] if cond(u[j]))
        ix=slots[table]
        a=np.asarray([ix[j][4]for j in k],dtype=int)
        b=np.asarray([ix[j][1]for j in k],dtype=int)
        active=np.any(a[:,armed]!=b[:,armed],axis=1)
        types=np.array([group[j] if a0 else 'none' for j,a0 in zip(k,active)])
        assert not np.any((types=='none')&active)
        y=np.array([u[j]['gold1']for j in k])[:,None]
        yield title,k,a,b,y,coeff,types,active
def info(title,keys,types,active):
    for t in ('none','roles','boundary','unquoted','multiple','total'):
        flag=types==t if t!='total'else np.ones(len(keys),bool)
        ids=[v for x,v in zip(flag,keys)if x]
        yield dict(experiment=title,source_class=t,common=len(keys),members=len(ids),touched_items=len(set(map(item,ids))),
            different_input=int(sum(active&flag)),key_digest=tag(ids)),flag
def original(file,sample):
    out={}
    for w in csvread(file):
        if w['metric']=='generation'and w['sample']==sample and w['comparison']=='all':
            key=w['experiment'],w['statistic'],w['weighting']
            assert key not in out
            out[key]=w
    return out
def collect(model,title,keys,types,active,before,after,y,coeff,out,baseline):
    assert before.shape==after.shape and np.all(before[~active]==after[~active])
    vals=(after==y).astype(int)-(before==y).astype(int)
    items,ii=np.unique([item(k)for k in keys],return_inverse=True)
    counts=np.bincount(ii)
    assert len(items)>1
    for effect,c in coeff.items():
        value=vals@c
        wt='item' if title in ('expa','stem') else 'pair'
        ref=baseline.get((title,effect,wt))
        assert ref is not None or not baseline,(model,title,effect,wt)
        for eq in (False,True):
            part=0.0
            draws=0.0
            for meta,mask in info(title,keys,types,active):
                v=value*mask
                pp,x,n=summarize(keys,v,eq)
                if meta['source_class']=='total':
                    assert abs(part-pp)<1e-8 and np.allclose(draws,x,atol=1e-8)
                    if ref and (wt=='item')==eq:
                        assert tag(keys)==ref['keyset'] and abs(float(ref['estimate'])-pp)<1e-6,(title,pp,ref)
                else:
                    part+=pp
                    draws=draws+x
                lo,hi=np.quantile(x,[.025,.975])
                # Additional diagnostic after observing concentration of the Qwen3 bridge changes.
                pieces=np.bincount(ii,weights=v)
                mass=counts
                if eq:pieces=pieces/counts;mass=np.ones_like(counts)
                jackknife=100*(pieces.sum()-pieces)/(mass.sum()-mass)
                assert abs(100*pieces.sum()/mass.sum()-pp)<1e-7
                out.append(dict(model=model,**meta,statistic=effect,weighting='item' if eq else 'pair',
                        contribution_pp=r(pp),lo=r(lo),hi=r(hi),increased=int(np.sum(v>0)),
                        decreased=int(np.sum(v<0)),sum=float(np.sum(v)),common_items=n,
                        omit_one_low=r(jackknife.min()),omit_one_high=r(jackknife.max()),
                        nonzero_items=int(sum(pieces!=0))))
def main():
    designs=list(cohorts())
    plan=[z for t,k,_,_,_,_,types,active in designs for z,_ in info(t,k,types,active)]
    assert len(plan)==30
    if '--design'in sys.argv:
        save(D/'correction_classes.csv',plan)
        for d in plan:
            if d['source_class']=='total':print(d['experiment'],d['common'],d['different_input'])
        return
    source='source_B200_24'
    def use(p):
        if p.exists():return True
        if '--available'in sys.argv:return False
        raise FileNotFoundError(p.name)
    result=[]
    for m in MODELS:
        if m in [MODELS[0],MODELS[3]]and use(D/('bridge24_'+m+'.csv.gz')):
            ref=original(D/('bridge24_'+m+'.csv.gz'),'correct_names')
            rec={v['id']:v['v'] for v in read(P/(m+'_bridge24.jsonl.gz'))}
            _,keys,_,_,y,_,types,active=next(t for t in designs if t[0]=='follow')
            before,after=[np.array([rec[k][j][0]for k in keys],object)for j in ('linux','post')]
            c={'RR_TT':[0,1,0,0,-1],'stem':[0,.5,.5,-.5,-.5],
               'options':[0,.5,-.5,.5,-.5],'interaction':[0,1,-1,-1,1]}
            collect(m,source,keys,types,active,before,after,y,c,result,ref)
        if not use(D/('panel_'+m+'.csv.gz')):continue
        ref=original(D/('panel_'+m+'.csv.gz'),'controlled_input')
        vals=[]
        for i,v,*_ in read(P/(m+'_panel.jsonl.gz')):
            assert i==len(vals)
            vals.append(v)
        arr=np.array(vals,object)
        for t,k,x1,x2,y,c,types,active in designs:
            collect(m,t,k,types,active,arr[x1],arr[x2],y,c,result,ref)
    if result:save(D/('correction_contributions'+('_interim'if '--available'in sys.argv else '')+'.csv'),result)
    print(len(result),'entries')
if __name__=='__main__':main()

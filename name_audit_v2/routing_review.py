"""Regrade a pre-existing optional routing projection. Never (re)train or select a route here."""
from autos24 import *
import sys
path=ROOT.parent/'mpr-router-study/routing_loop/runs/20261229_174816_561272_export_replay/routing_replay.csv.gz'
review=PROOF/'routing_projection.jsonl.gz'
def plan():
    if path.is_file():
        cache={r['pair_id']:r for r in gzread(path)}
        assert len(cache)==79020
        route=[];consistent={}
        for row in objs(REP/'rel/localized_questions.jsonl.gz'):
            x=cache.pop(row['pair_id'])
            req=x['predicted_di']=='D' and row['source_language']!=row['gui_language']
            chg=row['question_raw']!=row['question']
            assert req==bool(int(x['request_alignment']))
            assert chg==bool(int(x['v1_changed']))
            assert x['use_prediction']==('V1' if req and chg else 'O')
            key=pid(row),row['source_language']; f=int(x['fold'])
            assert consistent.setdefault(key,(f,x['predicted_di']))==(f,x['predicted_di'])
            route.append([relid(row),f,int(chg),int(req)])
        assert not cache and len(consistent)==13170
        rowsz(review,route)
        save(D/'routing_projection.json',dict(policy=filehash(path),projection=filehash(review),rows=len(route),
             note='retrospective frozen policy only, no fitting or method selection'))
    assert filehash(review)==read(D/'routing_projection.json')['projection']
    return {k:(f,c,r)for k,f,c,r in objs(review)}
def effects(a):
    o,v,g=a.T
    return dict(V1_O=v-o,gate_O=g-o,gate_V1=g-v)
def compare(tab,u,r,ids,before,edited,model,group,extra=None):
    n=len(ids)
    z=np.asarray([r[k]for k in ids])
    x0=np.asarray(before,object)
    x1=np.where(z[:,1],np.asarray(edited,object),x0)
    x2=np.where(z[:,2],x1,x0)
    a=np.stack([x0,x1,x2],1)
    mask0=np.ones(n,bool)
    keep=flags(u,ids,lambda v:v['keep'])
    x=pa.score(a,v1_original(u,ids))
    y=pa.score(a,v2_label(u,ids))
    bad=pa.invalid(a)
    arms=['O','V1','gate']
    if model==QW and group=='routing_grid':
        assert x.sum(axis=0).tolist()==[66057,65948,66084]
        print(now(),'all',x.sum(axis=0),y[keep].sum(axis=0))
    out=pa.audit_sets(u,ids,x,y,mask0,keep,group,model,arms,effects,(bad,bad),source='frozen gate, O if exact unchanged',masks=extra)
    if group=='routing_grid':
        mis=np.asarray([keys(k)[1]!=keys(k)[2]for k in ids])
        fold0=mis&(z[:,0]==0)
        assert sum(fold0)==12600 and list(x[fold0].sum(axis=0))==[10425,10364,10418]
        for s,g in [('development',mis & (z[:,0]>0)),('internal_check',fold0),('mismatch',mis)]:
            for name,c,v in [('v1',g,x),('common_v1',g&keep,x),('common_v2',g&keep,y),('v2',g&keep,y),('change',g&keep,y-x)]:
                addmask(out,ids,v,c,group,model,arms,effects,None if name=='change'else bad,sample=name,
                     comparison=s,diff=name=='change',source='frozen gate, O if exact unchanged')
    tab.extend(out)
    return x,y,keep
def main():
    u=meta(True);r=plan()
    table=[]
    def readfile(f):
        return {'::'.join((pid(x),x['question_language'],x['gui_language'])):x for x in gzread(REP/'rel'/f)}
    o=readfile('original.csv.gz');v=readfile('aligned.csv.gz')
    assert o.keys()==v.keys()==r.keys()
    for k,d in o.items():
        if k not in u:
            u[k]=dict(keep=True,pending=False,gold1=d['gold'],gold2=d['gold'])
    z=sorted(o)
    dup={(pid(x),x['locale'])for x in csvrows(D/'grid_warnings.csv') if 'duplicate' in x['flags']}
    sym=np.array([tuple(keys(k)[:2]) not in dup and tuple(keys(k)[::2]) not in dup for k in z])
    extra={d:np.array([o[k]['dimension']==d for k in z])for d in sorted({y['dimension']for y in o.values()})}
    extra['exclude_raw_duplicates']=sym
    compare(table,u,r,z,[o[k]['prediction']or None for k in z],[v[k]['prediction']or None for k in z],QW,'routing_grid',extra)
    full=[];raw=[]
    for m in MODELS:
        a,b=pred(m,'O'),pred(m,'V1')
        f={k for k in set(a)&set(b)if keys(k)[1]!=keys(k)[2]}
        full.append(f);raw.append((m,a,b))
    ids=sorted(set.intersection(*full))
    assert len(ids)==10947
    j0=[];j1=[]
    for m,a,b in raw:
        x,y,keep=compare(table,u,r,ids,golden(a,ids,u,'generation'),golden(b,ids,u,'generation'),m,'routing_REL')
        j0.append(x);j1.append(y)
    avg=np.mean(j0,axis=0)
    diff=100*(avg[:,2]-avg[:,1]).mean()
    assert abs(diff+.227)<.0006
    avg2=np.mean(j1,axis=0)
    for name,m,v in [('v1',np.ones(len(ids),bool),avg),('common_v1',keep,avg),('common_v2',keep,avg2),('v2',keep,avg2),('change',keep,avg2-avg)]:
        t=[]
        addmask(t,ids,v,m,'routing_REL','seven_mean',['O','V1','gate'],effects,sample=name,diff=name=='change',
                metric='mean_generation',source='frozen E7 panel, jointly resampled')
        for d in t:
            for k in ['correct','wins','losses']:d.pop(k,None)
        table.extend(t)
    write('routing',table)
    print(now(),len(table),len(z),len(ids),int(sum(keep)))
if __name__=='__main__':main()

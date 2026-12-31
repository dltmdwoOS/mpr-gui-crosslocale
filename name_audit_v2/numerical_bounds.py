"""Finite, alias-consistent alternatives to a parsed answer under score ties.
No change to the scoring protocol. --extract reads a sealed SQLite snapshot.
Without --extract, checks the emitted files with the offline audit bundle.
"""
from pathlib import Path
import json
import csv
import io
from collections import Counter,defaultdict
import argparse
import itertools
import hashlib
import numpy as np
from verify_results import read,h,load,tables,design,M,P,D,N

ROOT=N/'work/v24/panel'
CH='ABCD'
JOBS={'rel_D':['R_O','C_O','F_R'],'rel_I':['R_O','C_O','F_R'],
      'expa':['T_O','R_T','R_O'],'follow':['T_O','R_T','R_O'],
      'stem':['Rstem_O','Ropts_O','stem_minus_options']}
ARMS={'rel':list('ORCF'),'expa':list('OTR'),'follow':list('OTR'),
      'stem':['O','R_stem','R_opts','R']}
STAGES={'v2':[(1,2,1)],'change':[(1,2,1),(0,1,-1)],'controlled_input':[(1,1,1),(4,1,-1)]}

def extract(m):
    from panel_replay import prepare,unpack
    from tables24 import rowsz
    data=json.loads((P/f'{m}_receipt.json').read_text())
    src=ROOT/m/data['edition']
    with (src/'predictions.sqlite').open('rb')as stream:
        assert hashlib.file_digest(stream,'sha256').hexdigest()==data['sha']
    z=prepare(m,ROOT,N/'reviewed')
    out=unpack(z,src)
    assert len(out)==55372==data['n']
    rowsz(P/f'{m}_answer_logp.jsonl.gz',([j,out[j]['logp']]for j in range(len(out))))

def records(m):
    a=[]
    for j,y,z,*_ in read(m+'_panel'):
        assert j==len(a)
        a.append([-1 if y is None else CH.index(y),CH.index(z)])
    q=[]
    for j,logp in read(m+'_answer_logp'):
        assert j==len(q)
        q.append(logp)
    q=np.asarray(q,dtype=np.float64)
    a=np.asarray(a,dtype=np.int16)
    assert q.shape==(len(a),4) and np.isfinite(q).all() and np.array_equal(q.argmax(1),a[:,1])
    return a,q

def matrices(klist,eligible,tag,slot):
    ids=[k for k in klist if eligible(k)]
    assert ids
    arms=ARMS[tag]
    items=[k.rsplit('::',2)[0] for k in ids]
    weight='item' if tag in ('expa','stem') else 'pair'
    n=Counter(items)
    w=np.array([100./len(n)/n[i] for i in items] if weight=='item' else [100./len(ids)]*len(ids))
    assert abs(w.sum()-100)<1e-8
    a=np.asarray([[slot[k][j] for j in (0,1,4)]for k in ids],int)
    assert a.shape==(len(ids),3,len(arms)) and a.min()>=0
    return ids,weight,w,{t:a[:,j]for j,t in enumerate((0,1,4))}

def aggregate(terms):
    # An input shared between versions and across arms must have one answer.
    # The four columns are the total payoff of choosing the four letters.
    j,g,w=map(np.concatenate,zip(*terms,strict=True))
    slots,ri=np.unique(j,return_inverse=True)
    payoff=np.zeros((len(slots),4))
    np.add.at(payoff,(ri,g),w)
    return slots,payoff

def extrema(labels,gaps,payoff,maxgap):
    positions=np.arange(len(labels))
    cap=gaps<=maxgap+1.e-10
    current=np.where(labels>=0,payoff[positions,labels],0.)
    flexible=(labels>=0)&cap[positions,labels]&(cap.sum(axis=1)>1)
    choice=np.where(flexible[:,None],payoff,current[:,None])
    low=np.where(cap,choice,np.inf).min(1)
    high=np.where(cap,choice,-np.inf).max(1)
    assert (low<=current+1.e-10).all() and (current<=high+1.e-10).all()
    return (int(flexible.sum()),int((high-low>1.e-10).sum()),current.sum(),low.sum(),high.sum())

def test():
    # p and q occur twice; choosing B for one arm and A for an identical
    # input elsewhere must be impossible. Include a fixed, unparsed row.
    js=np.array([5,5,8,8,10])
    gs=np.array([0,0,1,2,1])
    ws=np.array([1.,-1.,3.,-2.,1.])
    ids,a=aggregate([(js,gs,ws)])
    assert ids.tolist()==[5,8,10]
    lab=np.array([0,2,-1])
    d=np.array([[0,0,0,0],[1,.125,0,0],[1,0,0,0]])
    assert extrema(lab,d,a,0)==(2,1,-2.,-2.,0.)
    assert extrema(lab,d,a,.125)==(2,1,-2.,-2.,3.)
    for maxgap in [0,.125]:
        ok=[]
        for sample in itertools.product(range(4),range(4),[-1]):
            if d[1,sample[1]]>maxgap:continue
            z=dict(zip(ids,sample,strict=True))
            ok.append(sum(w for j,g,w in zip(js,gs,ws,strict=True)if z[j]==g))
        assert extrema(lab,d,a,maxgap)[-2:]==(min(ok),max(ok))

def run(m,u,blocks):
    result=[]
    name='panel_'+m
    a,q=records(m)
    gaps=q.max(axis=1)[:,None]-q
    load(name)
    ref=tables.pop(name)
    for exp,stats in JOBS.items():
        t='rel' if exp.startswith('rel_') else exp
        slots=blocks[t]
        def eligible(k):
            if t=='rel':
                return u[k]['eligible2'] and u[k]['dep'][:1].upper()==exp[-1]
            return u[k]['keep'] if t=='stem' else u[k]['primary2']
        ids,weight,w,index=matrices(sorted(slots),eligible,t,slots)
        assert all((u[k]['eligible1'] if t=='rel'else t=='stem' or u[k]['primary1'])for k in ids)
        order=h(ids)
        gold={i:np.array([CH.index(u[k]['gold'+str(i)])for k in ids])for i in (1,2)}
        names,coef=design(t,ARMS[t])
        for stat in stats:
            c=coef[:,names.index(stat)]
            for stage,ops in STAGES.items():
                terms=[(index[loc][:,j],gold[g],sign*c[j]*w)for loc,g,sign in ops for j in np.flatnonzero(c)]
                positions,payoff=aggregate(terms)
                for j,metric in enumerate(('generation','first_label')):
                    if j and stage=='controlled_input':continue
                    record=ref[exp,m,metric,stage,weight][stat]
                    assert record['keyset']==order and len(ids)==int(record['n'])
                    for d in (0.,.125):
                        nf,ne,now,lo,hi=extrema(a[positions,j],gaps[positions],payoff,d)
                        assert abs(float(record['estimate'])-now)<1e-6,(m,exp,stat,stage,metric,now,record['estimate'])
                        result.append(dict(model=m,experiment=exp,sample=stage,weighting=weight,
                           metric=metric,statistic=stat,gap=d,n=len(ids),unique_slots=len(positions),
                           flexible=nf,effective=ne,observed=round(float(now),7),
                           min_pp=round(float(lo),7),max_pp=round(float(hi),7),keyset=order))
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--extract',action='store_true')
    ap.add_argument('--model',choices=M)
    args=ap.parse_args()
    test()
    u={r['id']:r for r in read('inclusion')}
    blocks=defaultdict(dict)
    for k,t,s,_ in read('slots'):
        assert k not in blocks[t]
        blocks[t][k]=s
    for m in ([args.model] if args.model else M):
        if args.extract:extract(m)
        rows=run(m,u,blocks)
        stream=io.StringIO()
        out=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
        dest=D/(m+'_numerics.csv')
        if args.extract:dest.write_bytes(stream.getvalue().encode())
        assert dest.read_bytes()==stream.getvalue().encode()
        print(m,'alias-consistent sensitivity',len(rows))
if __name__=='__main__':main()

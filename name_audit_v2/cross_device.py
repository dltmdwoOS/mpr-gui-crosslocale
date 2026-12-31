"""Read-only comparison of fixed renderings across solver execution contracts (TRANSFER_KO)."""
import hashlib
import json
from collections import defaultdict,Counter
import numpy as np
import sys
from stress import N,P,D,read,save,summarize,r,tag,MODELS

def digest(t):
    return hashlib.sha256(t.encode('utf-8')).hexdigest()
def same(index,root,u,slot):
    inp=list(read(index/'inputs.jsonl.gz'))
    texts=list(read(root/'text.jsonl.gz'))
    groups=[x[1]for x in read(root/'groups.jsonl.gz')]
    seen=set()
    n=Counter()
    for k,_,img,g1,g2,b,c,refs in read(root/'index.jsonl.gz'):
        assert k not in seen
        seen.add(k)
        st=u[k]
        assert (img,g1,g2,b,c)==tuple(st[z]for z in ['sha','gold1','gold2','primary1','primary2'])
        for v,ii,on in [('arch',0,b),('v1',0,c),('v2',1,c)]:
            if not on:continue
            for arm,j in enumerate([0,4,1]):
                g,off=refs[v][j]
                case,_,t=groups[g][off]
                txt=texts[t]
                row=slot['follow'][k][ii][arm]
                h=digest(json.dumps([img,txt],ensure_ascii=False,separators=(',',':')))
                assert case==k and inp[row]==[h,img,digest(txt)], (k,arm,v)
                n[v]+=1
    assert seen=={k for k in slot['follow'] if u[k]['primary1'] or u[k]['primary2']}
    assert n['arch']==4174*3 and n['v1']==n['v2']>0
    print('validated native vs panel inputs',dict(n),flush=True)

def output(ident,keys,old,new,arms,contrasts,log,missing,metric):
    a=np.asarray(old,object)
    b=np.asarray(new,object)
    assert a.shape==b.shape==(len(keys),len(arms)) and len(keys)>0
    assert set(a.flat)|set(b.flat)<=set('ABCD')|{None}
    def score(name,x,y,**kw):
        change=y-x
        for eq in (False,True):
            diff,dr,num=summarize(keys,change,eq)
            l,h=np.quantile(dr,[.025,.975])
            if not eq:
                left=x.mean()*100
                right=y.mean()*100
            else:
                _,ii=np.unique([k.rsplit('::',2)[0] for k in keys],return_inverse=True)
                w=1/np.bincount(ii)[ii]
                left=np.average(x,weights=w)*100
                right=np.average(y,weights=w)*100
            assert abs(right-left-diff)<1e-7
            log.append(dict(**ident,metric=metric,statistic=name,weight='item'if eq else 'pair',
                           n=len(keys),missing=missing,items=num,reference=r(left),panel=r(right),
                           drift_pp=r(diff),lo=r(l),hi=r(h),increases=int(sum(change>0)),decreases=int(sum(change<0)),
                           **dict(dict(same_including_both_missing='',same_parsed='',both_parsed='',reference_missing='',
                                panel_missing='',both_missing=''),**kw),keys=tag(keys)))
    def eval_labels(gold,z):
        return (gold[:,None]==z).astype(np.int16)
    gold=np.array([U[k]['gold'+str(ident['scored_key'])] for k in keys])
    x,y=eval_labels(gold,a),eval_labels(gold,b)
    for i,lbl in enumerate(arms):
        together=(a[:,i]!=None)&(b[:,i]!=None)
        un=(a[:,i]==None)&(b[:,i]==None)
        same=a[:,i]==b[:,i]
        score(lbl,x[:,i],y[:,i],same_including_both_missing=int(sum(same)),same_parsed=int(sum(same&together)),
              both_parsed=int(sum(together)),reference_missing=int(sum(a[:,i]==None)),
              panel_missing=int(sum(b[:,i]==None)),both_missing=int(sum(un)))
    for name,coef in contrasts:
        score(name,x@coef,y@coef)

U={}
def investigate(m,src,slots,dry=False):
    old=defaultdict(dict)
    for t,k,a,b in read(P/(m+'_archive.jsonl.gz')):
        assert k not in old[t]
        old[t][k]=(a,b)
    for k,(a,b)in old['OT'].items():
        if k in old['rel']:
            old['follow'][k]=(a+[old['rel'][k][0][1]],b+[old['rel'][k][1][1]])
    tab=[]
    if not dry:
        for j,g,f,*_ in read(P/(m+'_panel.jsonl.gz')):
            assert len(tab)==j
            tab.append((g,f))
    result=[]
    def family(name,t,arms,tests,cond):
        for j,met in enumerate(['generation','first']):
            keys=[k for k in slots[t] if cond(U[k])]
            ids=[k for k in keys if k in old[t]]
            l=[old[t][k][j]for k in ids]
            v=l if dry else [[tab[a][j]for a in slots[t][k][0]]for k in ids]
            output(dict(model=m,experiment=name,compared_to='archived',version='v1',scored_key=1),ids,l,v,arms,tests,result,len(keys)-len(ids),met)
    for d in ['dependent','independent']:
        family('orcf_'+d,'rel','ORCF',[('R-O',[-1,1,0,0]),('C-O',[-1,0,1,0]),('F-O',[-1,0,0,1])],
               lambda u:u['eligible1'] and u['dep']==d)
    for typ in ['expa','follow']:
        family(typ,typ,'OTR',[('R-T',[0,-1,1]),('R-O',[-1,0,1])],lambda u:u['primary1'])
    family('stem','stem',['O','R_stem','R_opts','R'],[('R_stem-O',[-1,1,0,0]),('R_opts-O',[-1,0,1,0])],lambda u:True)
    if m in ('qwen3_vl_8b','internvl35_4b') and not dry:
        src={r['id']:r for r in read(P/(m+'_bridge24.jsonl.gz'))}
        for j,met in enumerate(['generation','first']):
            for v,keys in [('arch',[k for k in slots['follow']if U[k]['primary1']]),
                           ('slot',[k for k in slots['follow']if U[k]['primary2']]),
                           ('post',[k for k in slots['follow']if U[k]['primary2']]),
                           ('post-slot',[k for k in slots['follow']if U[k]['primary1']and U[k]['primary2']])]:
                vs=['slot','post'] if v=='post-slot'else [v]
                cols=[int(z=='post') for z in vs]
                l=[[src[k]['v'][z][j][a] for z in vs for a in (0,4,1)] for k in keys]
                b=[[tab[a][j]for z in cols for a in slots['follow'][k][z]] for k in keys]
                if v=='post-slot':
                    fields=['before_O','before_T','before_R','after_O','after_T','after_R']
                    tests=[('change_R-T',[0,1,-1,0,-1,1])]
                else:
                    fields='OTR'
                    tests=[('R-T',[0,-1,1]),('R-O',[-1,0,1])]
                output(dict(model=m,experiment='follow',compared_to='native_B4',version=v,
                     scored_key=1 if v=='arch' else 2),keys,l,b,fields,tests,result,0,met)
    if dry:assert all(abs(i['drift_pp'])<1e-8 for i in result)
    return result
def run():
    dry='--partial'in sys.argv
    idx=N/'work/v24/partial' if dry else P
    root=idx/'native'if dry else P.parent/'resume/factorial'
    U.update({w['id']:w for w in read(idx/'inclusion.jsonl.gz')})
    slot=defaultdict(dict)
    for k,t,v,_ in read(idx/'slots.jsonl.gz'):
        assert k not in slot[t]
        slot[t][k]=v
    same(idx,root,U,slot)
    files=[]
    for m in MODELS:
        if '--available'in sys.argv and not (P/(m+'_panel.jsonl.gz')).exists():continue
        files.extend(investigate(m,idx,slot,dry))
    if not dry and files:save(D/('execution_shift'+('_interim'if '--available'in sys.argv else '')+'.csv'),files)
    print('execution contrasts',len(files),'self'if dry else 'measured')
if __name__=='__main__':run()

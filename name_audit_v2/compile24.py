"""Version 2.4 compiler over the validated v1+2.3 manifest. No scoring data."""
from revise import *
from topup import MAP,FINAL,JOBS,lock
from build import cross, stems, setv, kinds, stored, triple, dup, FIVE, tcaches, nor
from collections import defaultdict
import ledger,translate24
from itertools import product
def output(partial=False):return Y/('partial' if partial else 'final')

def rejoin(m,ctx,ref=None,tr=None):
    """Independent right-to-left assembler, with explicit per-role checks."""
    fields_={}
    for f in F:
        a=m['fields'][ctx][f]
        src=sorted(m['spans'][ctx][f],key=lambda r:r['start'],reverse=True)
        dst=m['spans'][ref or ctx][f]
        assert len(src)==len(dst)
        right=len(a)
        for r in src:
            lo,hi=r['start'],r['end']
            assert hi<=right and a[lo:hi]==r['text']
            v,=[s['text']for s in dst if s['ref_id']==r['ref_id']]
            a=a[:lo]+(tr[r['text']] if tr is not None else v)+a[hi:]
            right=lo
        fields_[f]=a
    return fields_
def checktri(m):
    # 3-language composition and reversibility at the occurrence level,
    # including identical surfaces with distinct, role-specific IDs.
    out=0
    refs={l:{(f,s['start'],s['end']):s['ref_id'] for f in F for s in spans[f]}
          for l,spans in m['spans'].items() if spans}
    inverse={l:{v:k for k,v in r.items()} for l,r in refs.items()}
    for l,r in refs.items():assert len(r)==len(inverse[l])
    for src,r in refs.items():
        for via in refs:
            if via==src:continue
            mids=[inverse[via][idx] for idx in r.values()]
            assert [inverse[src][refs[via][k]]for k in mids]==list(r)
            for dst in refs:
                if dst in [via,src]:continue
                assert [inverse[dst][refs[via][k]]for k in mids]==[inverse[dst][idx]for idx in r.values()]
                out+=1
    return out
def hasdup(f,normalized=False):
    if not f:return None
    return len({nor(f[c])if normalized else f[c] for c in 'ABCD'})<4
def maps():
    return [list(objs(X/'map1')),list(objs(X/'mappings_v2.jsonl')),
            list(objs(Y/'boundary.jsonl')),list(objs(MAP))]
def universe(partial=False):
    out=ledger.universe('v24/'+output(partial).name)
    for k,r in out.items():
        if r['v1']:continue
        _,q,g=keys(k)
        i=r['index']
        r.update(keep=not invalid(i,q,g),pending=pending(i,q,g),gold2=corrected(i,q,r['gold1']))
    return out
def compile_inputs(partial=False):
    review=lock()
    v1,prev,edge,after=maps()
    final=output(partial)
    final.mkdir(exist_ok=True)
    prior_ok=read(N/'rerun_plan.json')
    assert prior_ok['inputs']==read(X/'final/counts.json')
    if not partial:
        receipt=read(OUT/'translation_receipt.json')
        assert receipt['records']==filehash(translate24.EX/'mlx_records.jsonl') and receipt['review']==review
    regenerated=translate24.allrows(not partial)
    ctr=Counter()
    cache,old,_,_,_=tcaches({pid(m):m for m in v1},False)
    cols=defaultdict(set)
    for r in objs(FINAL/'patches.jsonl'):cols[pid(r),r['locale']].add(r['field'])
    for a in after:ctr['three_locale_paths']+=checktri(a)
    assert ctr['three_locale_paths']==43740
    plan=[]
    allkeys=set()
    v=final/'pairs.jsonl.gz'
    tmp=final/'pending.gz'
    with tmp.open('wb') as raw, gzip.GzipFile(fileobj=raw,filename='',mtime=0,mode='wb') as h:
        for original in objs(X/'final/pairs.jsonl.gz'):
            k=original['id']
            p,q,g=keys(k)
            i=original['index']
            assert p==INDEX[i] and k not in allkeys
            allkeys.add(k)
            one,pre=original['v1'],original['v2']
            diag=q==g
            four='fr' not in (q,g) and 'ja' not in (q,g)
            allowed=cols[p,q]|cols[p,g]
            ctr['real']+=1
            ctr['eligible']+=original['eligible1']
            ctr['mismatch']+=not diag
            r=dict(original)
            for name in ['linux_T0','dup2','primary2','shape','answer_edit','translation']:r.pop(name,None)
            r['keep']=not invalid(i,q,g)
            r['pending']=pending(i,q,g)
            r['eligible2']=original['eligible1'] and r['keep']
            r['gold2']=corrected(i,q,r['gold1'])
            if r['keep']:assert corrected(i,g,r['gold1'])==r['gold2']
            for flag in ['eligible2','pending','keep']:ctr[flag]+=r[flag]
            ctr['key_rescore']+=r['eligible2'] and r['gold2']!=r['gold1']
            r['edge']=mid=setv(edge[i],q,g)
            r['v2']=two=setv(after[i],q,g)
            for m,txt in [(edge[i],mid),(after[i],two)]:
                assert txt['O']==one['O']==m['fields'][q] and txt['F']==one['F']==m['fields'][g]
                assert txt['R']==rejoin(m,q,g) and txt['C']==rejoin(m,g,q)
                assert all({f for f in F if txt[a][f]!=one[a][f]}<=allowed for a in 'RC')
            for unit,prior in [('overall',one),('from23',pre),('scope',mid)]:
                for a in 'ORCF':
                    diff=two[a]!=prior[a]
                    ctr[unit+'_'+a]+=diff
                    ctr[unit+'_4lang_'+a]+=diff and four
                    ctr[unit+'_eligible_'+a]+=diff and r['eligible1']
            split=r['split']
            if split!='-':
                def local(t,m):
                    if t is None:return None
                    assert set(t)==set(names(m,q))
                    txt=render(m,q,tr=t)
                    assert txt==rejoin(m,q,tr=t)
                    return txt
                if k in regenerated:
                    def translated(version,m):
                        u=regenerated[k][version]
                        if u is None or u['translations'] is None:return None
                        assert names(m,q)==u['job']['inputs']
                        return local(dict(zip(u['job']['inputs'],u['translations'],strict=True)),m)
                    r['linux_T0']=translated('before',v1[i])
                    mid['T']=translated('boundary',edge[i]) if names(v1[i],q)!=names(edge[i],q) else one['T']
                    two['T']=translated('after',after[i])
                    if two['T'] is None:r['translation']='pending' if partial else 'failed_first_generation'
                    elif not r['linux_T0']:r['translation']='mlx_old_missing'
                    elif r['linux_T0']==one['T']:r['translation']='mlx_old_equal'
                    else:r['translation']='mlx_old_drift'
                    ctr[split+'_T_requested']+=1
                else:
                    t=cache.get(k,{})
                    two['T']=local(t,after[i])
                    mid['T']=local(t,edge[i])
                    r['translation']='unchanged'
                    assert mid['T']==one['T']
                    if two['T']!=one['T']:
                        changed={f for f in F if two['T'][f]!=one['T'][f]}
                        assert changed<=cols[p,q] and i in (167,251),(i,k,changed)
                        r['translation']='stored_new_occurrences'
                        ctr[split+'_T_reused_new_site']+=1
                if two['T'] and prev[i]['spans'][q]==after[i]['spans'][q]:assert two['T']==pre['T']
                if two['T'] is None:ctr[split+'_T_missing']+=1
                if r['translation']=='mlx_old_drift':ctr[split+'_T_linux_drift']+=1
                if two['T'] and two['T']!=one['T']:ctr[split+'_T_changed']+=1
                d1=[a for a in 'ORT' if hasdup(one[a])]
                d2=[a for a in 'ORT' if hasdup(two[a])]
                base=split=='dev' or (r['eligible1'] and r['dep']=='dependent')
                assert d1==r['dup1'] and r['primary1']==(base and not ('T' in d1 and 'O' not in d1))
                r['primary2']=base and r['keep'] and two['T'] is not None and not ('T' in d2 and 'O' not in d2)
                r['dup2']=d2
                r['dup_norm2']=[a for a in 'ORT' if hasdup(two[a],True)]
                r['shape'],r['answer_edit']=kinds(two['R'],two['T'],r['gold2'])
                for z,x in [('1',d1),('2',d2)]:
                    ctr[split+'_primary_v'+z]+=r['primary'+z]
                    ctr[split+'_symmetric_v'+z]+=r['primary'+z] and not x
                ctr[split+'_added_to23']+=r['primary2'] and not original['primary2']
                ctr[split+'_new_to1']+=r['primary2'] and not r['primary1']
                if split=='follow' and r['primary2']:
                    five=cross(two)
                    z=stored(k,five,r['gold2'],r['sha'],r['asset'])
                    z.update(change=r['shape'],duplicates=d2)
                    plan.append(z)
                if split=='follow' and r['primary1']:
                    for name,x in cross(two).items():
                        if x and x!=cross(one)[name]:ctr['five_'+name]+=1
            h.write((pack(r)+'\n').encode())
    assert len(allkeys)==13143 and ctr['eligible']==10714 and ctr['mismatch']==10950 and ctr['dev_primary_v1']==4736 and ctr['follow_primary_v1']==4174
    if v.exists() and not partial:assert filehash(tmp)==filehash(v)
    tmp.replace(v)
    assert len(plan)==ctr['follow_primary_v2']
    plan.sort(key=lambda r:r['id'])
    writejsonl(final/'factorial.jsonl',plan)
    save(final/'counts.json',dict(review=review,rows=ctr,partial=partial,compiled=filehash(v),
         factorial_hash=filehash(final/'factorial.jsonl'),source=filehash(N/'compile24.py')))
    print(now(),ctr)
if __name__=='__main__':compile_inputs('--partial' in sys.argv)

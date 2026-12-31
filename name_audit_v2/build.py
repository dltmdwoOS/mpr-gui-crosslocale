"""Build conditional inputs from pinned Git, never from edited worktrees. No prediction reads."""
from base import *
from layout import INDEX, corrected,invalid,pending
from correct import render,apply
from translation import FOUR,EXP,cache,names
from layout import lock
from collections import Counter,defaultdict
import sys,itertools,unicodedata
FIVE=['O','RR','RT','TR','TT']
def nor(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
def dup(f):return len({f[k] for k in 'ABCD'})<4
def cross(t):
    o,r,v=t['O'],t['R'],t['T']
    return dict(O=o,RR=r,RT=None if v is None else {**v,Q:r[Q]},TR=None if v is None else {**r,Q:v[Q]},TT=v)
def stems(t):return {'O':t['O'],'R':t['R'],'R_stem':{**t['O'],Q:t['R'][Q]},'R_opts':{**t['R'],Q:t['O'][Q]}}
def setv(v,q,g):return dict(O=render(v,q),R=render(v,q,g),C=render(v,g,q),F=render(v,g))
def stored(k,fields_,gold,sh,p):
    return dict(id=k,gold=gold,image=str((RAW/'images'/p).relative_to(ROOT)),sha256=sh,
                texts={a:join(t)if t else None for a,t in fields_.items()})
def tcaches(ms,partial):
    allT={}
    old=cache()
    fail=Counter()
    spans=defaultdict(dict)
    for root in [FOUR,EXP,FOLLOW]:
        for s in lines(root+('T_gemma_spans.jsonl.gz' if root==FOLLOW else 'T_gemma_first_spans.jsonl.gz')):
            p=pid(s)
            if s['split']=='pilot':continue
            k=s['pair_id']
            local=ms[p]['spans']
            f=s['field']
            for l,col in [(s['query_language'],'source_text'),(s['gui_language'],'screen_text')]:
                assert [r['text'] for r in local[l][f] if r['ref_id']==s['ref_id']]==[s[col]]
            a=s['source_text']
            assert spans[k].setdefault(a,s['translation'])==s['translation']
            fail['span_count']+=1
    for k,v in spans.items():
        z=old[k]
        assert set(v)==set(z['inputs'])
        if z['parse_ok']:
            assert all(v[u]==w for u,w in zip(z['inputs'],z['translations'],strict=True))
        else:
            assert k=='rel::5/manager_8.jpg::ru::en'
            fall={r['inputs'][0]:r['translations'][0] for r in lines(FOUR+'translations_gemma_parsefail.jsonl') if pid(r)==pid(z)}
            assert all(fall[u]==v[u] for u in v)
            fail['original_parsefail_group']+=1
        allT[k]=dict(v)
    jobs={(r['key'],r['version']):r for r in objs(X/'translator_jobs.jsonl')}
    fresh={}
    path=X/'mlx_records.jsonl'
    if path.exists():
        for r in objs(path):
            j=r['job']
            k=j['key'],j['version']
            assert k not in fresh and jobs[k]==j and r['contract']['job_hash']==filehash(X/'translator_jobs.jsonl')
            assert r['contract']['revision']=='86cc6a8dedbc456dd0e4af01a9d09f396f77e558'
            fresh[k]=r
    if not partial:assert jobs.keys()==fresh.keys(),(len(jobs),len(fresh))
    t2={}
    status={}
    for k,v in jobs:
        if v!='after':continue
        data=jobs[k,v]
        t2[k]=None
        status[k]='pending'
        if (k,v) not in fresh:continue
        s=fresh[k,v]['translations']
        same=fresh[k,'before']['translations']==old[k]['translations']
        if not s:
            status[k]='failed_first_generation'
        else:
            t2[k]=dict(zip(data['inputs'],s,strict=True))
            status[k]='mlx_old_equal' if same else 'mlx_old_drift'
        fail[status[k]]+=1
    before_linux={}
    for (k,v),r in fresh.items():
        if v!='before':continue
        assert old[k]['inputs']==r['job']['inputs']
        before_linux[k]=dict(zip(r['job']['inputs'],r['translations'],strict=True)) if r['translations'] else None
    return allT,t2,status,dict(fail),before_linux
def kinds(a,b,gold):
    if not a or not b:return 'pending','pending'
    changed=[f for f in 'ABCD' if a[f]!=b[f]]
    shape=('same','stem','options','both')[int(a[Q]!=b[Q])+2*bool(changed)]
    answer='none' if not changed else 'wrong_only' if gold not in changed else 'correct_only' if len(changed)==1 else 'correct_and_wrong'
    return shape,answer
def triple(m):
    total=0
    d={l:{s['ref_id']:s['text'] for f in F for s in cols[f]} for l,cols in m['spans'].items() if cols}
    for a,u in d.items():
        for b,v in d.items():
            assert u.keys()==v.keys()
            if a==b:continue
            for c,w in d.items():
                if c in (a,b):continue
                assert {z:w[z] for z in v if z in u}==w
                total+=1
    return total
def calc(partial=False):
    review=lock()
    tag='partial' if partial else 'final'
    folder=X/tag
    folder.mkdir(exist_ok=True)
    ms={pid(m):m for m in origin()}
    patches=list(objs(N/'patches.jsonl'))
    m2={pid(m):m for m in apply(list(ms.values()),patches)}
    assert m2=={pid(m):m for m in objs(X/'mappings_v2.jsonl')}
    allowed=defaultdict(set)
    for r in patches:allowed[pid(r),r['locale']].add(r['field'])
    tr,t2,status,stats,before_linux=tcaches(ms,partial)
    src={(r['id'],r['l']):r for r in objs(X/'keys.jsonl')}
    split={}
    oldOT={}
    for s,name in [('dev',MAIN),('follow',FOLLOW)]:
        for typ in ['OR','T']:
            for row in lines(name+typ+'_gemma_conditions.jsonl.gz'):
                k=row['pair_id'];arm=row['condition'][0]
                assert split.setdefault(k,s)==s and (k,arm) not in oldOT
                assert row['question']==join(fields(row))
                assert src[pid(row),row['gui_language']]['sha']==row['image_sha256']
                oldOT[k,arm]=fields(row)
    assert len(oldOT)==32820
    for r in lines(SCOPE+'rstem6_conditions.jsonl.gz'):
        k=r['pair_id'];a=r['condition']
        assert split[k]=='dev' and r['question']==join(fields(r))
        assert fields(r)==stems({arm:oldOT[k,arm] for arm in 'OR'})[a]
        assert src[pid(r),r['gui_language']]['sha']==r['image_sha256']
    old4={}
    for r in objs(ROOT/'followup_rel_4lang/data/rel_all_366/conditions_4lang.jsonl'):
        old4[r['pair_id'],r['condition']]=r['question']
    assert len(old4)==23424
    fact=json.loads(gzip.decompress((DB/'factorial.json.gz').read_bytes()))
    check={r['id']:r['texts'] for r in fact}
    out=[]
    plan=[]
    count=Counter()
    cohort=subset()
    exposure=[]
    for m in m2.values():count['three_locale_paths']+=triple(m)
    with gzip.open(folder/'pairs.jsonl.gz','wt') as h:
        for k,gr in itertools.groupby(lines(SIX+'conditions_6lang.jsonl.gz'),lambda r:r['pair_id']):
            p,q,g=keys(k)
            i=INDEX.index(p)
            rows={r['condition']:r for r in gr}
            assert set(rows)==set('ORCF')
            row=rows['O']
            bad=bool(row['source_issue'])
            ok=q!=g and not bad
            count['real']+=1
            count['mismatch']+=q!=g
            count['eligible']+=ok
            count['original_'+row['text_dependency']]+=ok
            count['multi_mismatch']+=int(q!=g and any(len(v)>1 for v in ms[p]['spans'][q].values()))
            before=setv(ms[p],q,g)
            after=setv(m2[p],q,g)
            gold=row['gold_answer']
            image=src[p,g]
            assert gold==image['gold']==src[p,q]['gold']
            for a,record in rows.items():
                assert fields(record)==before[a] and join(before[a])==record['question'],(k,a)
                assert list(record['options'])==list('ABCD') and record['gold_answer']==gold
                assert record['image_path'].endswith('/'+image['asset'])
                assert record['eligible_without_source_adjudication']==(not bad)
                if (k,a) in old4:
                    assert old4.pop((k,a))==record['question']
                    count['matched_4lang_rows']+=1
                    count['changed_4lang_'+a]+=before[a]!=after[a]
                count['changed_6lang_'+a]+=before[a]!=after[a]
                delta={f for f in F if before[a][f]!=after[a][f]}
                assert not delta or (a in 'RC' and delta<=allowed[p,q]|allowed[p,g]),(k,a)
                # Independent inverse-order splice using source slices, without the renderer.
                ctx=q if a in 'OR' else g
                name=q if a in 'OC' else g
                for f in F:
                    r=m2[p]
                    s=r['fields'][ctx][f]
                    for ref in sorted(r['spans'][ctx][f],key=lambda x:-x['start']):
                        repl,=[j for j in r['spans'][name][f] if j['ref_id']==ref['ref_id']]
                        s=s[:ref['start']]+repl['text']+s[ref['end']:]
                    assert s==after[a][f]
            assert before['O']==after['O']==ms[p]['fields'][q] and before['F']==after['F']==ms[p]['fields'][g]
            keep=not invalid(i,q,g)
            current_gold=corrected(i,q,gold)
            if keep and q!=g:assert current_gold==corrected(i,g,gold)
            sp=split.get(k,'-')
            extra={}
            if sp!='-':
                t=tr.get(k,{})
                assert names(ms[p],q)==list(t) or set(names(ms[p],q))==set(t)
                v=t2.get(k,t)
                before['T']=render(ms[p],q,tr=t)
                assert all(oldOT[k,a]==before[a] for a in 'ORT'),k
                if v is not None:assert set(v)==set(names(m2[p],q))
                after['T']=render(m2[p],q,tr=v) if v is not None else None
                assert before['T']==after['T'] or k in status
                count[sp+'_T_requested']+=k in status
                count[sp+'_T_pending']+=v is None
                count[sp+'_T_changed']+=v is not None and after['T']!=before['T']
                d1=[a for a in 'ORT' if dup(before[a])]
                d2=[a for a in 'ORT' if after[a] and dup(after[a])]
                base=sp=='dev' or (ok and row['text_dependency']=='dependent')
                h1=base and not('T' in d1 and 'O' not in d1)
                h2=base and keep and v is not None and not('T' in d2 and 'O' not in d2)
                if sp=='follow':
                    assert h1==(k in check)
                    if h1:assert check[k]=={a:join(w) for a,w in cross(before).items()}
                count[sp+'_primary_v1']+=h1
                count[sp+'_primary_v2']+=h2
                count[sp+'_symmetric_v1']+=h1 and not d1
                count[sp+'_symmetric_v2']+=h2 and not d2
                shape,answer=kinds(after['R'],after['T'],current_gold)
                extra=dict(primary1=h1,primary2=h2,dup1=d1,dup2=d2,shape=shape,answer_edit=answer,translation=status.get(k,'unchanged'))
                if k in before_linux:
                    # Preserve all three inputs separately. No post-hoc choice of translations.
                    val=before_linux[k]
                    local=render(ms[p],q,tr=val) if val is not None else None
                    extra['linux_T0']=local
                    count[sp+'_pre_drift']+=local!=before['T']
                    count[sp+'_pre_invalid']+=local is None
                    if status.get(k)=='mlx_old_equal':assert local==before['T']
                if sp=='follow' and h2:
                    v2=stored(k,cross(after),current_gold,image['sha'],image['asset'])
                    v2.update(change=shape,duplicates=d2)
                    plan.append(v2)
                exposure.append(dict(pair_id=k,split=sp,**{a:v for a,v in extra.items() if a!='linux_T0'},
                                     linux_replay_changed=extra.get('linux_T0',before['T'])!=before['T']))
            pp=dict(id=k,index=i,category=cohort.get(k,'outside'),split=sp,dep=row['text_dependency'],reason=(row['source_issue'] or {}).get('reason',''),
                    keep=keep,pending=pending(i,q,g),eligible1=ok,eligible2=ok and keep,diagonal=q==g,
                    gold1=gold,gold2=current_gold,asset=image['asset'],sha=image['sha'],v1=before,v2=after,**extra)
            print(pack(pp),file=h)
            count['eligible2']+=pp['eligible2']
            count['affected_R']+=ok and before['R']!=after['R']
            count['affected_C']+=ok and before['C']!=after['C']
            count['rescored']+=ok and keep and gold!=current_gold
    assert not old4
    assert [count[k] for k in ['real','mismatch','eligible','multi_mismatch','original_dependent','original_independent','dev_primary_v1','follow_primary_v1']]==[13143,10950,10714,2430,8922,1792,4736,4174],count
    writecsv(folder/'exposure.csv',exposure)
    plan.sort(key=lambda v:v['id'])
    assert len({r['id']for r in plan})==len(plan)==count['follow_primary_v2']
    writejsonl(folder/'factorial.jsonl',plan)
    save(folder/'counts.json',dict(review=review,tag=tag,rows=dict(count),T=stats,
        factorial_hash=filehash(folder/'factorial.jsonl')))
    print(now(),tag,dict(count))
if __name__=='__main__':calc('--partial' in sys.argv)

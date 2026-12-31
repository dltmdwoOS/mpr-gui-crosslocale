"""Dry-run only. Input identity, before/after translation comparability and cost. No solver launch."""
from base import *
from panel_plan import MODELS,TARGET,ARMS
from layout import lock
from build import cross,FIVE,stems
from translation import cache
from ledger import machine,universe
from solver import snap,detail
from collections import Counter,defaultdict
import re
def mlx():
    old=cache()
    calls=sorted(objs(X/'translator_jobs.jsonl'),key=lambda r:(r['key'], r['version']=='after'))
    rows=list(objs(X/'mlx_records.jsonl'))
    assert len(rows)==len(calls)==len({(r['key'],r['version']) for r in calls})
    assert len(set(sha(pack(r['contract'])) for r in rows))==1
    result=[]
    for i in range(0,len(rows),2):
        a,b=rows[i:i+2]
        k=calls[i]['key']
        assert calls[i:i+2]==[a['job'],b['job']] and calls[i+1]['key']==k
        assert a['job']['inputs']==old[k]['inputs'] and a['job']['inputs']!=b['job']['inputs']
        assert a['prompt_sha']!=b['prompt_sha']
        for v in [a,b]:
            m=re.search(r'\[.*\]',v['raw_output'],re.S)
            try:parsed=json.loads(m[0]) if m else None
            except ValueError:parsed=None
            if not isinstance(parsed,list) or len(parsed)!=len(v['job']['inputs']) or not all(isinstance(z,str) for z in parsed):parsed=None
            assert ([u.strip() for u in parsed] if parsed else None)==v['translations']
        result.append(dict(pair_id=k,before=a['prompt_sha'],after=b['prompt_sha'],pre_parsed=a['translations'] is not None,
            post_parsed=b['translations'] is not None,same_raw=old[k]['raw_output']==a['raw_output'],
            same_list=old[k]['translations']==a['translations'],old_digest=sha(old[k]['raw_output']),pre_digest=sha(a['raw_output']),
            post_digest=sha(b['raw_output']),run=b['run']))
    writecsv(N/'translation_check.csv',result)
    return dict(contract=rows[0]['contract'],calls=len(rows),unique=len(result),
                counts={k:sum(r[k] for r in result) for k in ('same_list','same_raw','pre_parsed','post_parsed')},
                input=filehash(X/'translator_jobs.jsonl'),raw=filehash(X/'mlx_records.jsonl'))
def main():
    tag=lock()
    run=mlx()
    print(run['counts'])
    stats=read(X/'final/counts.json')
    assert stats['review']==tag
    scope=universe()
    ledger=list(objs(N/'audit.jsonl'))
    assert len(ledger)==len(scope)==len(set(r['pair_id'] for r in ledger))==13176
    assert len(machine())==2196
    rows=list(objs(TARGET/'requests.jsonl'))
    for k,i in objs(TARGET/'linux.jsonl'):
        assert rows[i][1:3]==[scope[k]['sha'],join(scope[k]['linux_T0'])]
    aliases=list(objs(TARGET/'aliases.jsonl'))
    assert sum(sum(1 for _ in objs(X/'history'/QW/r['compact'])) for r in read(X/'history'/QW/'manifest.json'))==len(aliases)
    seen=set()
    tally=Counter()
    for k,t,a,b,c in aliases:
        assert (k,t,a) not in seen
        seen.add((k,t,a))
        r=scope[k]
        for idx,v in [(b,'v1'),(c,'v2')]:
            ref=stems(r[v])[a] if t=='stem' else r[v][a]
            if ref is None:
                assert idx is None
                continue
            d,h,text,asset,*_=rows[idx]
            assert d==sha(pack([h,text])) and h==r['sha'] and text==join(ref)
        if b!=c:tally[t+'_'+a]+=1
    output={}
    for m,rate in [(QW,1.887),(IV,1.263)]:
        s=snap(X/'final',m)
        a=s.plan
        assert a==read(X/'final'/m/'plan.json')
        assert list(objs(X/'final'/m/'groups.jsonl'))==json.loads(pack(list(detail(s))))
        assert a['physical']+a['aliases']==a['logical'] and a['physical']==a['reuse']+a['fresh']
        assert len(s.before_ref)==a['logical']
        assert len(s.linux_ref)==a['logical']-5*a['linux_pre_missing']
        check=[scope[r['id']] for r in s.rows]
        assert all(z['primary2'] and z['split']=='follow' and z['keep'] for z in check)
        assert all(t['texts']=={k:join(v)for k,v in cross(r['v2']).items()}for t,r in zip(s.rows,check,strict=True))
        amount=a['fresh']+a['paired_old']+a['smoke']
        output[m]=dict(**a,state='dry_run',old_rate=rate,minimum_rows=amount,if_incompatible=amount+a['reuse'],
                       seconds=round(amount/rate),seconds_if_no_reuse=round((amount+a['reuse'])/rate))
    panel={}
    for m in MODELS:
        v=read(TARGET/m/'plan.json')
        assert v['linux_sha']==filehash(TARGET/'linux.jsonl')
        assert v['requests_sha']==filehash(TARGET/'requests.jsonl') and v['aliases_sha']==filehash(TARGET/'aliases.jsonl')
        assert v['review']==tag and len(rows)==v['physical']
        panel[m]={**v,'state':'CPU_manifest_only'}
    result=dict(state='pre_inference_plan',revisions=[DEV,ARC,DIST],inputs=stats,translation=run,changed_physical_identity=tally,
                bridge=output,panel=panel,relative_paths=['work/final/factorial.jsonl','work/final/pairs.jsonl.gz',
                'work/panel/requests.jsonl','work/panel/aliases.jsonl'],coverage_sha=filehash(N/'audit.jsonl'))
    save(N/'rerun_plan.json',result)
    print(now(),tally,'physical per model',len(rows),'bridge minimum',sum(v['minimum_rows']for v in output.values()))
if __name__=='__main__':main()

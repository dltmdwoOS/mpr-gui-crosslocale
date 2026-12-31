"""Shape, identity, calibration and resumability checks. CPU only."""
from base import *
from audit_runtime import readonly,batch_digest
TARGET=X/'panel'
MODELS=sorted(read(N/'models.json'))
from contextlib import closing
from mpr_crosslocale.inference.answer_parser import parse_label
from collections import Counter
import sqlite3
from types import SimpleNamespace

def prepare(m,target=TARGET,index=N,known=MODELS):
    assert __debug__ and m in known
    d=target/m
    meta=read(index/'schedule.json')
    plan=read(d/'plan.json')
    assert meta['preflight']==filehash(index/'rerun_plan.json')
    assert meta['ordered_sha']==filehash(target/'screens.jsonl')
    assert plan['requests_sha']==filehash(target/'requests.jsonl')
    assert plan['aliases_sha']==filehash(target/'aliases.jsonl')
    assert plan['linux_sha']==filehash(target/'linux.jsonl')
    assert plan['review']==meta['review']
    assert meta['old'][m]['old_sha']==filehash(d/'historic_checks.json')
    assert meta['old'][m]['prompts_sha']==filehash(d/'historic_prompts.jsonl')
    old=read(d/'historic_checks.json')
    prompts=dict(objs(d/'historic_prompts.jsonl'))
    assert sha(pack(sorted(prompts.items())))==old['hash']
    if 'layers_sha'in plan:assert plan['layers_sha']==filehash(target/'layers.jsonl')
    if 'choice_sha'in plan:assert plan['choice_sha']==filehash(target/'choice.jsonl')
    if 'retry_sha'in plan:assert plan['retry_sha']==filehash(target/'retry.jsonl')
    table=list(objs(target/'requests.jsonl'))
    groups=list(objs(target/'screens.jsonl'))
    assert len(groups)==meta['screens'] and len(table)==meta['slots']
    assert sorted(i for v in groups for i in v['slots'])==list(range(len(table)))
    assert all(z[0]==sha(pack(z[1:3])) for z in table)
    direct=[]
    for b in old['controls']:
        direct.append(dict(slots=b['slots'],inspect=False,old=b['old_batch']))
    for i,g in enumerate(groups):
        assert g['n']==i and {table[j][1]for j in g['slots']}=={g['sha']}
        assert set(g['checks'])<=set(g['slots']) and batch_digest(g['slots'],table)==g['digest']
        for j in g['checks']:
            direct.append(dict(slots=[j],inspect=True,old=''))
    for i,t in enumerate(direct):
        t.update(n=i,digest=batch_digest(t['slots'],table))
    return SimpleNamespace(**locals())
def init(db,identity):
    db.execute('PRAGMA synchronous=FULL')
    db.execute('create table if not exists meta(id integer primary key, digest text)')
    db.execute('create table if not exists units(stage text, n integer,digest text,answers text,run text,primary key(stage,n))')
    row=db.execute('select digest from meta where id=0').fetchone()
    if row is None:
        assert not db.execute('select count(*) from units').fetchone()[0]
        with db:db.execute('insert into meta values(0,?)',(identity,))
    else:assert row[0]==identity,'run contract differs'
def record(db,stage,unit,answers,run):
    assert len(unit['slots'])==len(answers['rows'])
    with db:db.execute('insert into units values(?,?,?,?,?)',(stage,unit['n'],unit['digest'],pack(answers),run))
def validate(db,stage,work):
    current=db.execute('select n,digest from units where stage=? order by n',(stage,)).fetchall()
    assert len(current)<=len(work)
    for i,(n,digest) in enumerate(current):
        assert i==n==work[i]['n'] and work[i]['digest']==digest,'stale group, order or input'
    return len(current)
def scan(db,z,stage,require_all=False):
    work=z.direct if stage=='native' else z.groups
    n=validate(db,stage,work)
    if require_all:assert n==len(work)
    q='select n,digest,answers,run from units where stage=? order by n'
    for i,d,a,r in db.execute(q,(stage,)):
        job=work[i]
        info=json.loads(a)
        assert job['digest']==d and r
        if stage!='native':
            assert sorted(j for part in info['parts'] for j in part)==list(range(len(job['slots'])))
            assert info['prefix']>0
        for slot,item in zip(job['slots'],info['rows'],strict=True):
            assert item['label']==parse_label(item['raw']) and item['first'] in list('ABCD')
            assert item['length']>0 and len(item['prompt'])==64
            if slot in z.prompts:assert item['prompt']==z.prompts[slot],(slot,'prompt hash differs')
            if stage!='native':
                assert len(item['ids'])==len(item['mask'])==64 and 1<=len(item['generation'])<=2
                assert len(item['logp'])==4
        yield job,info,r
def calibration(db,z):
    old=Counter()
    baseline={}
    by={w['old_batch']:w for w in z.old['controls']}
    for job,v,_ in scan(db,z,'native',True):
        if job['inspect']:
            j,=job['slots']
            assert j not in baseline
            baseline[j]=v['rows'][0]
        else:
            src=by[job['old']]
            for a,b in zip(src['original'],v['rows'],strict=True):
                assert a['prompt']==b['prompt']
                old['n']+=1
                for k in ('label','first'):old[k]+=a[k]==b[k]
    assert old['n']==z.meta['old'][z.m]['native']
    checked=Counter()
    flips=[]
    for job,v,_ in scan(db,z,'paired'):
        if not job['checks']:break
        for i,slot in enumerate(job['slots']):
            if slot not in job['checks']:continue
            origin=baseline.pop(slot)
            r=v['rows'][i]
            assert v['media']==origin['media'] and v['media']
            assert all(r[k]==origin[k]for k in ('ids','mask','prompt','length')),(slot,'token receipt')
            checked['n']+=1
            for k in ('label','first','raw'):checked[k]+=r[k]==origin[k]
            if any(r[k]!=origin[k]for k in ('label','first','raw')):flips.append(slot)
    assert not baseline and checked['n']==z.meta['probe_n']
    return dict(original_native=dict(old),native_paired=dict(checked),different=flips,
        pass_gate=all(checked[k]/checked['n']>=.98 for k in ('label','first')))
def unpack(z,folder,complete=True):
    db_path=folder/'predictions.sqlite'
    if complete:
        receipt=read(folder/'complete.json')
        assert receipt['sha']==filehash(db_path) and receipt['contract_sha']==filehash(folder/'contract.json')
    result={}
    with closing(readonly(db_path)) as db:
        assert db.execute('pragma integrity_check').fetchone()==('ok',)
        assert db.execute('select digest from meta where id=0').fetchone()[0]==filehash(folder/'contract.json')
        assert {r[0] for r in db.execute('select distinct stage from units')}=={'native','paired'}
        gate=calibration(db,z)
        assert gate==read(folder/'probe.json') and gate['pass_gate']
        for job,ans,run in scan(db,z,'paired',complete):
            for i,r in zip(job['slots'],ans['rows'],strict=True):
                assert i not in result
                result[i]=dict(**r,run=run,n=job['n'])
    if complete:assert len(result)==len(z.table)
    return result

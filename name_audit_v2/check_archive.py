"""Rerun DEV checks against the original archives without writing into any original directory."""
from base import *
import sys, runpy
from collections import Counter
from followup_rel_4lang.method_dev.rel_bridge.models import memory
if not __debug__:
    raise RuntimeError('Archive validation requires Python assertions.')
E=ROOT/'evidence_review_20261229'
sys.path.insert(0,str(E/'checks'))
import lib
cache=X/'evidence_replay'
run=Path(os.environ['MPR_ARCHIVE_REPLAY']).resolve() if 'MPR_ARCHIVE_REPLAY' in os.environ else None
if run:
    assert run.parent==X.resolve() and '_evidence_' in run.name
    dest=run/'fresh'
    assert dest.is_dir() and not dest.is_symlink()
else:
    dest=cache
lib.E=dest
tasks=('grids','follow','external','screens','controls','orcf','retrieval','extra','lineage','provenance','flow','index')
def grid():
    import grids
    grids.dep={x['parallel_id']:x['text_dependency'][0].upper() for x in lib.csvr('data/diagnosis/annotations.csv')}
    def persist(m,stage,y):
        with gzip.open(dest/(m+'_'+stage+'.jsonl.gz'),'wt',compresslevel=1) as h:
            for k,v in y.items():
                if k[0].startswith('rel::'):print(pack(['::'.join(k),*v]),file=h)
        return y
    proc,iv=grids.proc,grids.iv35
    grids.proc=lambda m,s,*args:persist(m,s,proc(m,s,*args))
    grids.iv35=lambda t:persist(lib.M[2],'O',iv(t))
    grids.run()
def launch(task):
    assert run and task in tasks,'Use bash name_audit_v2/check_archive.sh with an empty output directory'
    assert not (run/(task+'.ok')).exists()
    for step in tasks[:tasks.index(task)]:assert (run/(step+'.ok')).is_file(),step
    assert __debug__ and memory()['headroom_gib']>10 and memory()['disk_free_gib']>15
    for name in ('lib',task):
        p=E/'checks'/(name+'.py')
        assert p.read_bytes()==archive(str(p.relative_to(ROOT)),DEV)
    print(now(),task,'start',flush=True)
    if task=='grids':grid()
    else:runpy.run_path(str(E/'checks'/(task+'.py')),run_name='__main__')
    (run/(task+'.ok')).write_text(now())
    print(now(),task,'end',flush=True)
def verify():
    assert __debug__
    prior={r['name']:r for r in csvrows(N/'v1_checks.csv')}
    assert len(prior)==32
    if not run:
        for name,r in prior.items():
            assert filehash(cache/name)==r['current']
        print('Historical 32-file cache checked. Use check_archive.sh for an independent replay.')
        return
    assert all((run/(t+'.ok')).is_file() for t in tasks)
    source=E.relative_to(ROOT)
    listing=subprocess.check_output(['git','-C',str(ROOT),'ls-tree','--name-only',DEV+':'+str(source)]).decode().splitlines()
    frozen={f for f in listing if f.endswith('.csv')}
    private={'B1_clock.csv','B4_Venus_invalid.csv'}
    assert len(frozen)==37 and not frozen&private and private<=prior.keys()
    assert {p.name for p in dest.glob('*.csv')}==frozen|private
    checks=[]
    for p in sorted(dest.glob('*.csv')):
        raw=E/p.name
        frozen_source=p.name in frozen
        sig=sha(archive(str(source/p.name),DEV)) if frozen_source else prior[p.name]['original']
        if frozen_source or raw.is_file():
            assert filehash(raw)==sig,p.name
            assert Counter(map(pack,csvrows(raw)))==Counter(map(pack,csvrows(p))),p.name
        if p.name in prior:assert prior[p.name]['original']==sig
        assert sig==filehash(p),f'Byte mismatch: {p.name}'
        checks.append(dict(name=p.name,n=sum(1 for _ in csvrows(p)),
                           source='DEV' if frozen_source else 'sealed_local_v1',sha256=sig))
    names={m+'_'+tag+'.jsonl.gz' for m in lib.M for tag in ('O','V1')}|{'qwen_O.jsonl.gz','internvl_O.jsonl.gz'}
    assert {p.name for p in dest.glob('*.jsonl.gz')}==names
    if cache.exists():
        for name in names:
            assert Counter(map(pack,objs(cache/name)))==Counter(map(pack,objs(dest/name))),name
    expected=N/'reviewed/primary/archive_replay.csv'
    actual=run/'archive_replay.csv'
    writecsv(actual,checks)
    assert actual.read_bytes()==expected.read_bytes()
    if not cache.exists():dest.rename(cache)
    print('Verified fresh outputs of all 12 stages, 39 CSVs and 16 REL files.')
if __name__=='__main__':
    if len(sys.argv)==1:verify()
    else:
        assert len(sys.argv)==2
        launch(sys.argv[1])

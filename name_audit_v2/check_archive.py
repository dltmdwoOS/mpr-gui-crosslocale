"""Rerun DEV checks against the original archives without writing into any original directory."""
from base import *
import sys, runpy, csv, io
from collections import Counter
from followup_rel_4lang.method_dev.rel_bridge.models import memory
E=ROOT/'evidence_review_20261229'
sys.path.insert(0,str(E/'checks'))
import lib
dest=X/'evidence_replay'
dest.mkdir(exist_ok=True)
lib.E=dest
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
    assert __debug__ and memory()['headroom_gib']>10 and memory()['disk_free_gib']>15
    print(now(),task,'start',flush=True)
    if task=='grids':grid()
    else:runpy.run_path(str(E/'checks'/(task+'.py')),run_name='__main__')
    print(now(),task,'end',flush=True)
def verify():
    checks=[]
    for p in sorted(dest.glob('*.csv')):
        old=list(csvrows(E/p.name));new=list(csvrows(p))
        exact=Counter(map(pack,old))==Counter(map(pack,new))
        checks.append(dict(name=p.name,n=len(new),same_rows=exact,original=filehash(E/p.name),current=filehash(p)))
        if not exact:print(p.name,len(old),len(new),'check')
    writecsv(N/'v1_checks.csv',checks)
    print(sum(v['same_rows'] for v in checks),'/',len(checks))
if __name__=='__main__':
    if len(sys.argv)==1:verify()
    else:launch(sys.argv[1])

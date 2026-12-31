"""Read only sealed decisions. Common row schema used in the audited statistical tables."""
from base import *
from revise import OUT, Y
from pathlib import Path
from collections import Counter,defaultdict
import paired as pa
import numpy as np
import itertools,io
from contextlib import contextmanager
D=OUT/'tables'
D.mkdir(parents=True,exist_ok=True)
PROOF=OUT/'predictions'
A=M/'reports/rel_bridge'
EARLY=M.parent/'artifacts/qwen3_single4090_20261107'
SUMMARY=read(A/'summary.json')
@contextmanager
def stream(p):
    p.parent.mkdir(exist_ok=True,parents=True)
    tmp=p.with_name('.'+p.name+'.pending')
    with tmp.open('wb') as raw,gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=6) as h:
        with io.TextIOWrapper(h,encoding='utf-8',newline='') as dest:
            yield dest
    tmp.replace(p)
def gzrows(path,rows,cols=None):
    rows=iter(rows)
    first=next(rows,None)
    assert first
    with stream(path) as f:
        w=csv.DictWriter(f,cols or list(first),lineterminator='\n')
        w.writeheader();w.writerow(first);w.writerows(rows)
def gzread(p):
    with gzip.open(p,'rt',newline='') as f:yield from csv.DictReader(f)
def jsonz(p):
    with gzip.open(p,'rt') as h:return json.load(h)
def savejsonz(p,obj):
    with stream(p) as h:h.write(pack(obj)+'\n')
def rowsz(p,rows):
    with stream(p) as h:
        for r in rows:h.write(pack(r)+'\n')
def write(tab,rows):
    gzrows(D/(tab+'.csv.gz'),rows,pa.COLS)
def meta(partial=False):
    """Portable post-classification keys, independent of scores and full generated strings."""
    from compile24 import universe,output
    path=PROOF/'inclusion.jsonl.gz'
    if partial and path.exists():
        return {a['id']:a for a in objs(path)}
    u=universe(partial)
    if not partial:
        rowsz(path,({k:v for k,v in r.items() if k not in ('v1','v2','edge','asset','linux_T0')}
                    for r in sorted(u.values(),key=lambda a:a['id'])))
        save(PROOF/'inclusion.json',dict(parent=filehash(output()/'pairs.jsonl.gz'),sha=filehash(path),n=len(u)))
    return u
def flags(u,ids,fn):
    return np.asarray([bool(fn(u[k]))for k in ids])
def addmask(table,ids,x,mask,experiment,model,arms,effects,bad=None,metric='generation',
            sample='v2',comparison='all',kind='paired',equal=None,source='replay',diff=False):
    ix=np.where(mask)[0]
    if len(ix):
        table.extend(pa.data([ids[i]for i in ix],x[ix],sample,experiment,model,arms,effects,
                             None if bad is None else bad[ix],metric,kind,comparison,equal,source,diff))
def identify(ids):
    return sha(pack(sorted(ids)))
def partition(ids,langs=True):
    a,b=np.array([keys(i)[1:]for i in ids]).T
    masks={s+'-'+t:(a==s)&(b==t) for s,t in sorted(set(zip(a,b)))}
    if langs:
        for l in L:
            tuples={'q_'+l:a==l,'g_'+l:b==l,'omit_'+l:(a!=l)&(b!=l)}
            masks.update({n:m for n,m in tuples.items()if 0<int(sum(m))<len(m)})
    return masks
def chk(tab,ref,sample='v1',compare='all'):
    vals={r['statistic']:r for r in tab if r['sample']==sample and r['comparison']==compare}
    assert vals and set(r['n']for r in vals.values())=={ref['n']} and set(r['items'] for r in vals.values())=={ref['items']}
    for k,x in ref['pp'].items():
        r=vals[k]
        est=[r[key]for key in ('estimate','lo','hi')]
        assert np.allclose(x,est,atol=1.1e-7,rtol=0),(k,est,x)
        if k in ref['wins_losses'] and 'wins' in r:assert [r['wins'],r['losses']]==ref['wins_losses'][k]
    for key,v in ref['correct'].items():assert vals['accuracy_'+key]['correct']==v
def v1_original(u,ids):
    return pa.gold(u,ids,'gold1')
def v2_label(u,ids):
    return pa.gold(u,ids,'gold2')
def perf(tab,what,cmp='all',sample='v2'):
    return [r for r in tab if r['statistic']in what and r['comparison']==cmp and r['sample']==sample]

"""기준 Git 객체를 읽는 CPU 검증 공통 함수."""
import csv, gzip, io, json, hashlib, re, sys, os, subprocess as sp, itertools, unicodedata
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo
E=Path(__file__).resolve().parents[1]; root=E.parent; dist=root.parent/'mpr-reproduction'
D='0bc7e2de05b30befca035cda4c6b4b8b3b081bfe'
A='e312f66fd906d40cb456f36c24887cb3caa161d9'
T='5213236afdaf666a430a477587a420a81dac7b5e'
P='followup_20261115_20261128/'
R='followup_rel_4lang/method_dev/reports/'
F='followup_rel_4lang/artifacts/'
L=root/'followup_rel_4lang/method_dev/artifacts'
M='qwen3_vl_8b qwen3_vl_4b internvl35_8b internvl35_4b internvl25_8b uitars_15_7b minicpm_v45'.split()
langs='en zh th ru fr ja'.split()
def git(*args):return sp.check_output(['git',*args],cwd=root)
def files(ref):
 return {t.split('\t',1)[1]:t.split()[2] for t in git('ls-tree','-r',ref).decode().splitlines()}
arc=files(A+':'+P.rstrip('/')); dev=files(D); dis=files(T)
def paths(s,fs=arc):return sorted(p for p in fs if re.search(s,p))
def one(s,fs=arc):
 a=paths(s,fs);assert len(a)==1,(s,len(a),a[:3]);return a[0]
def data(p):
 if isinstance(p,Path): b=p.read_bytes()
 else:
  h=arc.get(p) or dev.get(p) or dis[p]
  b=git('cat-file','blob',h)
 assert not b.startswith(b'version https://git-lfs.github.com/'),p
 return gzip.decompress(b) if b.startswith(b'\x1f\x8b') else b
def lines(p):return data(p).decode('utf-8-sig').splitlines()
def js(p):return json.loads(data(p))
def jl(p):return list(map(json.loads,lines(p)))
def csvr(p):return list(csv.DictReader(io.StringIO(data(p).decode('utf-8-sig'),newline='')))
def sha(x):return hashlib.sha256(x if isinstance(x,bytes) else x.encode()).hexdigest()
def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
def write(name,rows):
 rows=list(rows);assert rows,name
 with (E/(name+'.csv')).open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator='\n')
  w.writeheader();w.writerows(rows)
def log(*args):print(datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds'),*args,flush=True)
def boot(ids,vals,seed=20261109,equal=False):
 g=np.unique(ids,return_inverse=True)[1];n=np.bincount(g)
 a=np.asarray(vals,float).reshape(len(g),-1)
 b=np.zeros((len(n),a.shape[1]));np.add.at(b,g,a)
 if equal:b=b/n[:,None];n=np.ones(len(n))
 rng=np.random.default_rng(seed)
 z=[]
 for j in range(100):
  ix=rng.integers(len(n),size=(100,len(n)))
  z.append(b[ix].sum(1)/n[ix].sum(1)[:,None])
 return np.vstack([b.sum(0)/n.sum(),np.percentile(np.concatenate(z),[2.5,97.5],axis=0)]).T*100
def stats(z):return dict(zip(['pp','lo','hi'],map(lambda v:round(float(v),7),z)))
def key(x):return (x['parallel_id'],x['source_language'],x['gui_language'])
def csvprint(d,n=350):print(str(d)[:n])
Q='followup_rel_6lang/data/rel_all_366/'
X='expA_translation_6lang_20261115/work/'
Y='model_expansion_20261116/vast4090b_frja/addon/followup_rel_6lang/b2_frja/expA6_all6_inputs/'
S='model_expansion_20261118/rstem6_vast4090c/inputs/rstem6_conditions.jsonl.gz'
H='expA_translation_heldout_20261125/work/'
if not __debug__:raise SystemExit('assertions required')
import tarfile
W=F+'new_models_expA_20261115/translation/work/'
def analysis(m):return 'analysis_6lang_20261116/out_'+m+'_full6/'
def mixed(m):return 'analysis_rstem6_20261118/out_'+m+'/'
def extract(m,mode,seg):
 # Predictions are uncompressed for hashing. Some 4-language records are archived in tar.
 if seg=='old' and m in [M[1],M[3],M[5]]:
  path=one(f'packages/{m}/sizes_.*tar.gz$',dev)
  with tarfile.open(root/path) as tar:
   n=one('/'+('expa_full/predictions' if mode=='expa' else 'rel_full/results')+'.jsonl$',tar.getnames())
   return path+'!'+n,tar.extractfile(n).read(),json.load(tar.extractfile(str(Path(n).parent/'run_contract.json')))
 if seg=='old' and m==M[6]:p=one('^model_results.*/minicpm/adapted/'+mode+'_full/'+('predictions' if mode=='expa' else 'results')+'.jsonl.gz')
 elif seg=='old' and mode=='expa':p=one('expA_8b_20261114/'+('qwen3' if m==M[0] else 'internvl35')+'/expA_.*/full/predictions.jsonl$',dev)
 elif seg=='old':p=F+'qwen3_single4090_20261107/full_rel/results.jsonl.gz'
 else:
  exp='rel6'+('new' if seg=='new' else '') if mode=='rel' else 'rstem6' if mode=='stem' else 'expA6'
  ps=paths('^model_results.*/'+exp+'_'+m+'/full/'+('results' if mode=='rel' else 'predictions')+'.jsonl.gz')
  assert len({arc[x] for x in ps})==1 or len({sha(data(x)) for x in ps})==1,ps
  p=ps[0]
 return p,data(p),js(str(Path(p).parent/'run_contract.json'))
def segments(m):return ['full'] if m==M[4] else ['old','new']
def hashed(x):return sha(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')))
import sqlite3
def read_db(p):
 assert not Path(str(p)+'-wal').exists() or Path(str(p)+'-wal').stat().st_size==0
 return sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)

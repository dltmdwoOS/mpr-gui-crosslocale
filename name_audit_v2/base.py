"""Immutable evidence. All derived artifacts go under this directory."""
from pathlib import Path
import csv, gzip, hashlib, json, os, subprocess
from datetime import datetime
from zoneinfo import ZoneInfo
N=Path(__file__).resolve().parent
ROOT=N.parent
X=N/'work'
X.mkdir(exist_ok=True)
K=X/'MPR_Name_Audit_Kit'
ARC='e312f66fd906d40cb456f36c24887cb3caa161d9'
DEV='138039839477f6728547e13d484bcf92a1076281'
DIST='5213236afdaf666a430a477587a420a81dac7b5e'
PREFIX='followup_20261115_20261128/'
SIX='followup_rel_6lang/data/rel_all_366/'
MAIN='model_expansion_20261116/vast4090b_frja/addon/followup_rel_6lang/b2_frja/expA6_all6_inputs/'
FOLLOW='expA_translation_heldout_20261125/work/'
SCOPE='model_expansion_20261118/rstem6_vast4090c/inputs/'
M=ROOT/'followup_rel_4lang/method_dev'
DB=M/'artifacts/rel_bridge_v1'
RAW=ROOT/'01_code/data/raw/mpr_gui_bench'
L=('en','zh','ru','th','fr','ja')
Q='question_stem'
F=(Q,*'ABCD')
IV='internvl35_4b'
QW='qwen3_vl_8b'
def now(): return datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds')
def pack(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def sha(b):return hashlib.sha256(b if isinstance(b,bytes) else b.encode()).hexdigest()
def filehash(p):
    with p.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def archive(path,rev=ARC):
    return subprocess.check_output(['git','-C',str(ROOT),'show',rev+':'+(PREFIX if rev==ARC else '')+path])
def lines(path):
    b=archive(path)
    if path.endswith('.gz'):b=gzip.decompress(b)
    yield from map(json.loads,b.splitlines())
def read(p):return json.loads(p.read_bytes())
def save(p,obj):
    t=p.with_suffix('.tmp')
    t.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    t.replace(p)
def writecsv(p,rows,keys=None):
    rows=iter(rows)
    one=next(rows,None)
    with p.open('w',newline='') as h:
        w=csv.DictWriter(h,keys or list(one))
        w.writeheader()
        if one:w.writerow(one)
        w.writerows(rows)
def csvrows(p):
    with p.open(encoding='utf-8-sig') as h:yield from csv.DictReader(h)
def writejsonl(path,data):
    with path.open('w') as out:
        for r in data:out.write(pack(r)+'\n')
def objs(p):
    with (gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) as src:yield from map(json.loads,src)
def fields(r):return {Q:r[Q],**r['options']}
def join(v):return ' '.join([v[Q]]+[k+': '+v[k] for k in 'ABCD'])
def pid(m):return m['parallel_id']
def keys(key):return key.rsplit('::',2)
def origin():
    raw=archive(SIX+'reference_mappings.jsonl')
    assert sha(raw)==read(K/'screen_v1/summary.json')['sha256'][SIX+'reference_mappings.jsonl']
    (X/'map1').write_bytes(raw)
    return list(map(json.loads,raw.splitlines()))
def sources():
    return {pid(m):m['locales'] for m in json.loads(archive(SIX+'manifest_366_6lang.json'))['items']}
def pics():return {(v['id'],v['l']):v for v in objs(X/'sources.jsonl')}
def subset():return {r['pair_id']:('seed100' if r['in_seed']=='1' else 'extra212') for r in csvrows(X/'replay/candidate_pairs.csv')}

"""Read-only seal and release checks. No Git post-processing and no calls to the experiment pipeline."""
import argparse, csv, hashlib, json, re, gzip
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DELIVER=ROOT/'reviewed'/'primary'
MANIFEST=ROOT/'SHA256SUMS'
PRIVATE=re.compile(rb'/(home|root|Users|mnt|Volumes|opt|tmp)/|hf_[a-zA-Z0-9]{25,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')
PUBLIC_EXT={'.csv','.jsonl','.gz','.json','.tsv','.py','.sh','.R','.md','.html','.sha256'}
def files():
    for p in sorted(ROOT.iterdir()):
        if p.name in ('work','__pycache__','SHA256SUMS'):continue
        assert not p.is_symlink()
        if p.is_dir():
            assert p.name in ('reviewed','lock_v2.0')
            for child in sorted(p.rglob('*')):
                assert not child.is_symlink()
                if child.is_file():yield child
        else:yield p
def manifest():
    records=[]
    for p in files():
        local=p.relative_to(ROOT).as_posix()
        assert p.name in ('.gitignore','.gitattributes') or p.suffix in PUBLIC_EXT,local
        assert p.stat().st_size<95*1024**2, local
        with p.open('rb')as f:content=hashlib.file_digest(f,'sha256').hexdigest()
        with (gzip.open if p.suffix=='.gz'else open)(p,'rb')as f:
            prev=b''
            for part in iter(lambda:f.read(131072),b''):
                assert b'\0'not in part,local
                if p.suffix not in ('.py','.sh','.R'):assert not PRIVATE.search(prev+part),local
                prev=part[-128:]
        records.append(f'{content}  {local}\n')
    return records
def read(p):
    with p.open(encoding='utf-8',newline='')as f:yield from csv.DictReader(f)
def verify_core(partial,checkpoint=False):
    a=ROOT/'work/v24/partial' if partial else DELIVER
    def lines(p):
        with p.open('r',encoding='utf-8')as f:
            for line in f:yield json.loads(line)
    ledger=list(lines(a/'audit.jsonl'))
    patches=list(lines(DELIVER/'patches.jsonl'))
    assert len(ledger)==len(set(r['pair_id']for r in ledger))==13176
    assert Counter(r['category']for r in ledger)==dict(seed100=100,extra212=212,outside=12864)
    assert sum(len(r['fields'])for r in ledger)==5*len(ledger)
    assert not any(set(r['changes'])-{'R','C','T'}for r in ledger)
    assert all(not r['independent_human']for r in ledger)
    assert {j for r in ledger for j in r['patch_lines']}==set(range(1,len(patches)+1))
    assert all(x[k]is not None for x in patches for k in ('parallel_id','locale','field','occurrence',
             'semantic_role','new_ref_id','new_span','source_hash','rationale','evidence','reviewer','version'))
    records=list(read(a/'impact.csv'))
    assert {r['patch']for r in records if r['patch'].startswith('N')}=={f'N{i+1:03}'for i in range(len(patches))}
    for r in records:
        assert int(r['exposed'])==sum(int(r[x])for x in ('seed100','extra212','outside'))
        assert int(r['actual_kept'])<=min(int(r['actual_text_change']),int(r['v2']))
    rows=list(read(a/'coverage.csv'))
    assert len(rows)==len(set((r['experiment_id'],r['run_id'],r['model'],r['split'],r['condition'])for r in rows))
    for r in rows:
        assert int(r['population'])==int(r['n_present'])+int(r['missing'])
        assert int(r['n_checked'])<=int(r['n_present'])
        if r['missing']!='0':assert r['missing_reason']
    print('links',len(records),'patches',len(patches),'experiments',len(rows),dict(Counter(r['status']for r in rows)))
    flow=list(read(a/'sample_decomposition.csv'))
    for r in flow:
        assert int(r['n1'])-int(r['removed'])==int(r['common'])==int(r['n2'])-int(r['entered'])
        assert abs(float(r['endpoint_shift'])-sum(float(r[z])for z in ('removal_shift','entry_shift','paired_change')))<1e-5
    checks=list(read(ROOT/'v1_checks.csv'))
    assert len(checks)==32 and all(x['same_rows']=='True'for x in checks)
    archive=DELIVER/'archive_replay.csv'
    if archive.exists() or not (partial or checkpoint):
        fresh=list(read(archive))
        assert len(fresh)==len(set(r['name'] for r in fresh))==39
        assert Counter(r['source'] for r in fresh)=={'DEV':37,'sealed_local_v1':2}
        assert {r['name'] for r in fresh if r['source']=='sealed_local_v1'}=={'B1_clock.csv','B4_Venus_invalid.csv'}
        assert all(re.fullmatch(r'[a-f0-9]{64}',r['sha256']) for r in fresh)
        sizes={r['name']:(r['n'],r['sha256']) for r in fresh}
        for r in checks:
            assert sizes[r['name']]==(r['n'],r['original'])==(r['n'],r['current'])
    if partial or checkpoint:return
    assert not any(x['status']=='pending'for x in rows)
    for name in ('coverage.csv','audit.jsonl','review_pending.csv','patches.jsonl','impact.csv','rerun_plan.json',
                 'CANDIDATES_KO.md','EXECUTION_KO.md',
                 'REPLAY.md','REPORT_KO.md','compare.html','results_delta.csv','role_index.csv.gz','items24.jsonl','role_frames.csv.gz'):
        assert (DELIVER/name).stat().st_size>0,name
    for x in read(ROOT/'reviewed/tables/independent_check.csv'):
        p=ROOT/'reviewed/tables'/(x['table']+'.csv.gz')
        with p.open('rb')as f:assert hashlib.file_digest(f,'sha256').hexdigest()==x['sha256']
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--write',action='store_true')
    ap.add_argument('--partial',action='store_true')
    ap.add_argument("--checkpoint",action="store_true")
    ns=ap.parse_args()
    assert __debug__ and sum((ns.write,ns.partial,ns.checkpoint))<=1
    rows=manifest()
    verify_core(ns.partial, ns.checkpoint)
    if ns.write:MANIFEST.write_text(''.join(rows))
    if not (ns.partial or ns.checkpoint):assert MANIFEST.read_text()==''.join(rows)
    print('checked',len(rows),'files','preliminary'if ns.partial else "checkpoint" if ns.checkpoint else "final")
if __name__=='__main__':main()

"""Offline transfer of audited replay plans. Public files contain no screenshot bytes or checkpoints.
For the seven solvers reconstruct every question from the audited fields and original model records.
Paths below are allowlisted; only sandboxed work directories may receive restored experiment files.
"""
from pathlib import Path
import argparse,hashlib,json,gzip,os,re,shutil,sys,fcntl
from replay_inputs import pack,read,filehash,contents,sha,proof,PROOF,FINAL,N,OUT

ROOT=N.parent
DEST=OUT/'resume'
WORK=N/'work'
BASE=WORK/'v24'
IMG=ROOT/'01_code/data/raw/mpr_gui_bench/images'
SUITES=['panel','four25','supplement112','extra_qwen3_vl_8b','extra_qwen3_vl_4b']
common=['requests.jsonl','aliases.jsonl','linux.jsonl','screens.jsonl','layers.jsonl','choice.jsonl','retry.jsonl']
def options(suite):
    index=OUT if suite=='panel' else OUT/suite
    setting=read(index/'schedule.json')
    models=sorted(setting['old'])
    assert models and len(models)==(7 if suite=='panel'else 1)
    return index,setting,models
def names(suite,models):
    for p in common:yield p
    for m in models:
        assert re.fullmatch(r'[a-z0-9_]+',m)
        for s in ['plan.json','historic_checks.json','historic_prompts.jsonl']:yield m+'/'+s
def write_gz(dest,raw):
    dest.parent.mkdir(exist_ok=True,parents=True)
    if dest.exists():
        assert gzip.decompress(dest.read_bytes())==raw
        return
    tmp=dest.with_suffix('.working')
    with tmp.open('xb') as f,gzip.GzipFile(filename='',fileobj=f,mtime=0,mode='wb',compresslevel=6) as g:g.write(raw)
    tmp.replace(dest)
def scan_text(raw):
    assert b'\0'not in raw
    assert not re.search(rb'/(home|Users|root|mnt|opt|Volumes)/|hf_[a-zA-Z0-9]{25,}',raw)
    raw.decode('utf-8')
def split_request(body,suite,cols=None):
    """Retain the first request's provenance fields. They never enter a prompt."""
    for j,z in enumerate(body.splitlines()):
        r=json.loads(z)
        assert sha(pack(r[1:3]))==r[0] and not Path(r[3]).is_absolute()and'..'not in Path(r[3]).parts
        if suite=='panel':
            assert cols[j]==tuple(r[1:3])
            yield r[3:]
        else:yield r
def export(suite):
    index,d,models=options(suite)
    source=BASE/suite
    dest=DEST/suite
    meta={}
    cols={}
    if suite=='panel':proof(PROOF,FINAL,collect=cols)
    for name in names(suite,models):
        p=source/name
        if not p.exists():
            assert name in ('choice.jsonl','layers.jsonl','retry.jsonl')
            continue
        raw=p.read_bytes()
        scan_text(raw)
        key=sha(raw)
        if name=='requests.jsonl':
            part=list(split_request(raw,suite,cols))
            assert len(part)==d['slots']
            raw=''.join(pack(r)+'\n'for r in part).encode()
        z=sha(raw)
        write_gz(dest/(z+'.gz'),raw)
        meta[name]=dict(content=key,stored=z)
    frozen=dict(suite=suite,table=meta,schedule=filehash(index/'schedule.json'),plan=filehash(index/'rerun_plan.json'))
    stamp=dest/'files.json'
    if stamp.exists():assert read(stamp)==frozen
    else:stamp.write_text(json.dumps(frozen,indent=2)+'\n')
    assert set(p.stem for p in dest.glob('*.gz'))=={x['stored']for x in meta.values()}
    print('Pack',suite,d['slots'],'slots',sum(p.stat().st_size for p in dest.glob('*.gz')),'bytes',flush=True)
def unpack(suite,target):
    index,d,models=options(suite)
    dest=DEST/suite
    frozen=read(dest/'files.json')
    assert frozen['suite']==suite and filehash(index/'schedule.json')==frozen['schedule']
    assert filehash(index/'rerun_plan.json')==frozen['plan']
    assert set(frozen['table'])<=set(names(suite,models))
    cols={}
    if suite=='panel':proof(PROOF,FINAL,collect=cols)
    for path,tag in frozen['table'].items():
        blob=tag['stored'];assert re.fullmatch('[0-9a-f]{64}',blob)
        raw=gzip.decompress((dest/(blob+'.gz')).read_bytes())
        assert sha(raw)==blob
        if path=='requests.jsonl'and suite=='panel':
            def extend():
                for j,ln in enumerate(raw.splitlines()):
                    h,text=cols[j]
                    yield [sha(pack([h,text])),h,text,*json.loads(ln)]
            raw=''.join(pack(r)+'\n' for r in extend()).encode()
        assert sha(raw)==tag['content'],path
        out=target/path
        assert out.resolve().is_relative_to(target.resolve())and not out.is_symlink()
        if out.is_file():
            assert filehash(out)==tag['content'],path
        else:
            out.parent.mkdir(exist_ok=True,parents=True)
            tmp=out.with_suffix(out.suffix+'.partial')
            with tmp.open('xb')as f:f.write(raw)
            tmp.replace(out)
    return index,d,models
def images(target):
    checked={}
    for r in contents(target/'requests.jsonl'):
        path=IMG/r[3]
        assert path.resolve().is_relative_to(IMG.resolve()) and path.is_file()
        if path not in checked:checked[path]=filehash(path)
        assert checked[path]==r[1] and sha(pack(r[1:3]))==r[0]
    print('Verified physical assets',len(checked),'unique SHA',len(set(checked.values())),flush=True)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('suite',choices=SUITES)
    parser.add_argument('--model')
    parser.add_argument('--pack',action='store_true',help='maintainer export from a prepared local plan')
    parser.add_argument('--images',action='store_true')
    parser.add_argument('--probe',action='store_true')
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--edition',default='p01')
    parser.add_argument('--limit',default=10,type=int)
    parser.add_argument('--budget',default=1792,type=int)
    args=parser.parse_args()
    if not __debug__:raise SystemExit('Do not use -O')
    assert re.fullmatch(r'p[0-9]{2}',args.edition)
    WORK.mkdir(exist_ok=True)
    target=WORK/'independent'/args.suite
    assert target.resolve().is_relative_to(WORK.resolve())
    with (WORK/'portable.lock').open('a')as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.pack:
            assert not args.run
            export(args.suite)
        assert shutil.disk_usage(WORK).free>2*1024**3
        index,d,models=unpack(args.suite,target)
        if args.images or args.run:images(target)
        import panel,panel_replay as pp
        if args.suite=='four25':panel.REG[models[0]]=read(N/'four25_weights.json')
        requested=[args.model]if args.model else models
        assert set(requested)<=set(models)
        if args.run:assert len(requested)==1 and os.getenv('RUN')
        for model in requested:
            args.model=model
            z=pp.prepare(model,target,index,known=models)
            if args.edition=='p03':
                import native_panel
                assert args.suite=='panel' and model==native_panel.MODEL and args.limit==1
                native_panel.run(args,z)
            else:
                panel.go(args,z)
if __name__=='__main__':main()

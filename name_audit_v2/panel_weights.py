"""Exact model files only. Pin every snapshot. Do not touch pre-existing caches."""
from base import *
import argparse,shutil,time,fcntl
from audit_runtime import memory
GiB=2**30
REG=read(N/'models.json')
def paths(m):
    hub=Path(os.environ['HF_HUB_CACHE']).resolve()
    assert hub==ROOT.parent/'.cache/huggingface/hub'
    spec=REG[m]
    root=hub/('models--'+spec['model'].replace('/','--'))
    snap=root/'snapshots'/spec['revision']
    return hub,root,snap
def ensure(s,additional):
    assert s['disk_free_gib']>17+additional/GiB,s
    assert s['headroom_gib']>6,s
def check_file(p,ref,hub):
    n,h,*git=ref
    assert p.is_file() and p.stat().st_size==n and p.resolve().is_relative_to(hub),p.name
    digest=filehash(p)
    if h:assert h==digest,p.name
    elif git:
        assert n<100*2**20
        assert hashlib.sha1(f'blob {n}\0'.encode()+p.read_bytes()).hexdigest()==git[0],p.name
    return digest
def require(m,fetch=False,probe=False,processor_only=False):
    hub,root,d=paths(m)
    v=REG[m]
    assert d.resolve().is_relative_to(hub) and root.resolve().is_relative_to(hub)
    files={k:ref for k,ref in v['files'].items()if not (processor_only and k.endswith('.safetensors'))}
    assert all(Path(k).name==k for k in files)
    missing=sum(a[0] for k,a in files.items()if not (d/k).is_file())
    print(now(),m,'missing_GiB',round(missing/GiB,3),memory(),flush=True)
    if probe:return
    if missing:
        assert fetch
        from huggingface_hub import hf_hub_download
        ensure(memory(),missing)
        receipts=X/'fetched'
        receipts.mkdir(exist_ok=True)
        before=receipts/(m+'.before.json')
        if not before.exists():
            save(before,dict(snapshot=d.name,root_exists=root.exists(),time=now(),already_cached=[k for k in files if (d/k).is_file()]))
        with (receipts/(m+'.jsonl')).open('a') as h:
            for k,ref in files.items():
                if (d/k).is_file():continue
                ensure(memory(),ref[0])
                t=time.monotonic()
                for attempt in range(3):
                    try:
                        got=hf_hub_download(v['model'],filename=k,revision=v['revision'],cache_dir=hub,token=False)
                        assert Path(got)==d/k
                        break
                    except (OSError,ConnectionError,TimeoutError) as exc:
                        print(now(),m,k,type(exc).__name__,attempt,flush=True)
                        if attempt==2:raise RuntimeError('Public snapshot unavailable')from None
                        time.sleep(5*(1+attempt))
                p=d/k
                raw=p.resolve()
                assert raw.is_relative_to(root) and p.stat().st_size==ref[0]
                receipt=dict(file=k,bytes=ref[0],time=now(),seconds=round(time.monotonic()-t,3),
                      uid=os.getuid(),inode=raw.stat().st_ino,link_inode=p.lstat().st_ino,
                      relative=str(raw.relative_to(root)))
                print(pack(receipt),file=h,flush=True)
                print(now(),m,k,round(ref[0]/GiB,3),receipt['seconds'],flush=True)
    sums={f:check_file(d/f,ref,hub)for f,ref in files.items()}
    if processor_only:return d,sums
    assert sum(k.endswith('.safetensors')for k in sums)>=2
    index=read(d/'model.safetensors.index.json')
    assert set(index['weight_map'].values())=={k for k in sums if k.endswith('.safetensors')}
    return d,sums
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('name',choices=REG)
    parser.add_argument('--fetch',action='store_true')
    parser.add_argument('--probe',action='store_true')
    parser.add_argument('--processor-only',action='store_true')
    opt=parser.parse_args()
    with (X/'fetch.lock').open('a') as hold:
        fcntl.flock(hold,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(opt.name,opt.fetch,opt.probe,opt.processor_only)

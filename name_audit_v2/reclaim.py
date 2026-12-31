"""Reclaim weight files introduced by this audit only, after receipt verification."""
from panel_weights import *
from revise import Y,OUT
import panel_replay
def available(m,release=False,edition='p01'):
    root=Y/'panel'
    result=root/m/edition
    done=read(result/'complete.json')
    assert done['status']=='DONE' and (X/done['run']/'exit_code').read_text().strip()=='0'
    assert filehash(result/'predictions.sqlite')==done['sha']
    assert filehash(result/'contract.json')==done['contract_sha']
    if m in (QW,IV):return
    f=X/'fetched'
    meta=f/(m+'.before.json')
    if not meta.exists() or read(meta)['root_exists']:return
    key=f/(m+'.release.json')
    if key.exists():return
    hub,model,path=paths(m)
    assert model.parent==hub and model.resolve()==model and path.resolve()==path
    assert read(meta)['snapshot']==path.name and not read(meta)['already_cached']
    assert {v.name for v in path.parent.iterdir()}=={path.name}
    assert not (model/'refs').exists() or not list((model/'refs').iterdir())
    panel_replay.unpack(panel_replay.prepare(m,root,OUT),result)
    before=read(result/'contract.json')['weights']
    receipts={v['file']:v for v in objs(f/(m+'.jsonl'))}
    pairs=[]
    for filename,d in REG[m]['files'].items():
        if not filename.endswith('.safetensors'):continue
        proof=receipts[filename]
        part=path/filename
        inode=part.resolve(strict=True)
        assert inode.parent==model/'blobs' and proof['relative']==str(inode.relative_to(model))
        assert part.is_symlink() and part.lstat().st_ino==proof['link_inode']
        assert inode.stat().st_ino==proof['inode'] and inode.stat().st_nlink==1
        assert inode.stat().st_uid==part.lstat().st_uid==proof['uid']==os.getuid()
        assert [v for v in path.iterdir()if v.resolve()==inode]==[part]
        assert check_file(part,d,hub)==before[filename]
        pairs.append((part,inode))
    assert pairs
    amount=sum(raw.stat().st_size for _,raw in pairs)
    print(now(),m,'new weights only',amount,'release',release,flush=True)
    if not release:return
    for link,raw in pairs:
        assert link.resolve()==raw and raw.stat().st_ino==receipts[link.name]['inode']
        link.unlink()
        raw.unlink()
    save(key,dict(model=m,files=[p.name for p,r in pairs],at=now(),bytes=amount,checked=done['sha']))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('model',choices=REG)
    p.add_argument('--release',action='store_true')
    opt=p.parse_args()
    with (X/'fetch.lock').open('a') as file:
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from recovery import choose
        available(opt.model,opt.release,choose(opt.model))

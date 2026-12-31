"""Single CPU slot. Resume only against the original input/implementation hashes."""
from diagnosis import *
import argparse,fcntl,shutil,time
R=ROOT.parent/'.cache/conda/envs/mpr-audit-r44/bin/Rscript'
RS=N/'diagnostic_models.R'
def jobs(mode):
    models=list(read(GL/'frames.json'))
    for m in ['qwen','internvl']:
        for v in ['v1','common_v1','v2']:yield m,v,'GEE'
    for m in models:
        for v in ['v1','common_v1','v2']:yield m,v,'REL'
    if mode=='core':return
    for m in models:
        for v in ['complete_grid','no_pending']:yield m,v,'REL'
    for m in models:
        for v in ['v1','common_v1','v2']:yield m,v,'RQ1'
    if mode=='base':return
    for m in models:
        for v in ['v2','common_v1','v1']:yield m,v,'RQ2'
def run(run_dir,mode):
    (GL/'tables').mkdir(exist_ok=True)
    lock=(GL/'run.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    run_dir=Path(run_dir)
    seq=list(jobs(mode))
    env={'script':filehash(RS),'helper':filehash(ROOT/'01_code/analysis/glmm_utils.R'),'frames':filehash(GL/'frames.json'),
         'R':filehash(R),'packages':subprocess.check_output([str(R),'--vanilla','-e',
        'p=installed.packages();cat(p[,1],sep=",");cat(p[,"Version"],sep=",")']).decode()}
    cfg=sha(pack(env))
    p=GL/'contract.json'
    if not p.exists():save(p,dict(contract=cfg,config=env))
    assert read(p)['contract']==cfg
    save(run_dir/'run.json',dict(start=now(),stages=seq,contract=cfg,cores=1,R='4.4',mode=mode))
    for i,(m,s,j)in enumerate(seq):
        dest=GL/'tables'/('.'.join((m,s,j,'csv')))
        if dest.is_file():
            v=list(csvrows(dest))
            assert len(v)==dict(REL=3,GEE=3,RQ1=1,RQ2=6)[j] and all(x['model']==m and x['sample']==s for x in v)
            continue
        assert filehash(GL/(m+'.csv.gz'))==read(GL/'frames.json')[m]['frame']
        cgroup=Path('/sys/fs/cgroup')
        free=(int((cgroup/'memory.max').read_text())-int((cgroup/'memory.current').read_text()))
        avail=free+int(dict(v.split()for v in (cgroup/'memory.stat').read_text().splitlines())['inactive_file'])
        assert avail>7*2**30 and shutil.disk_usage(GL).free>14*2**30
        st=time.monotonic()
        print(now(),'fit',i+1,len(seq),m,s,j,flush=True)
        cmd=[str(R),'--vanilla',str(RS),str(GL),m,s,j]
        t=subprocess.Popen(cmd,cwd=ROOT)
        while t.poll() is None:
            status=dict(time=now(),pid=t.pid,model=m,sample=s,analysis=j,done=i,total=len(seq),
                     elapsed=round(time.monotonic()-st,2),current_GiB=round(int((cgroup/'memory.current').read_text())/2**30,2))
            save(run_dir/'status.json',status)
            try:t.wait(55)
            except subprocess.TimeoutExpired:continue
        assert t.returncode==0 and dest.exists(),cmd[-3:]
        status.update(time=now(),elapsed=round(time.monotonic()-st,2),exit_code=t.returncode,file_sha=filehash(dest))
        with (run_dir/'metrics.jsonl').open('a')as f:print(pack(status),file=f)
        print(now(),'saved',dest.name,status['elapsed'],flush=True)
    summarize()
    save(run_dir/'status.json',dict(time=now(),stage='complete',total=len(seq)))
if __name__=='__main__':run(*sys.argv[1:])

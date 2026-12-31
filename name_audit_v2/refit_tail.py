"""A second, CPU-limited lane runs the far end of the pending RQ2 list.
The primary run consumes the head and independently checks completed CSVs.
"""
from diagnosis_run import GL,X,filehash,read,save,pack,sha,now,ROOT,R,RS,jobs,csvrows
from audit_runtime import memory
from pathlib import Path
import fcntl,os,subprocess,signal,sys,time

def fit_tail(folder,head):
    assert folder.parent.resolve()==head.parent.resolve()==X.resolve()
    lock=(GL/'tail.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    primary=read(head/'run.json')
    seq=list(jobs('all'))
    assert primary['stages']==[list(s)for s in seq]
    disk=read(GL/'contract.json')
    contract=disk['config']
    assert primary['contract']==disk['contract']==sha(pack(contract))
    assert contract['R']==filehash(R) and contract['script']==filehash(RS)
    assert contract['frames']==filehash(GL/'frames.json') and contract['helper']==filehash(ROOT/'01_code/analysis/glmm_utils.R')
    assert contract['packages']==subprocess.check_output([str(R),'--vanilla','-e',
        'p=installed.packages();cat(p[,1],sep=",");cat(p[,"Version"],sep=",")']).decode()
    phase=[i for i,(_,_,t) in enumerate(seq)if t=='RQ2'][-11:][::-1]
    save(folder/'run.json',dict(start=now(),contract=primary['contract'],primary=head.name,stages=[seq[i]for i in phase],
         cores=1,allowed_s_per_second=.80,minimum_separation=3,mode='reverse_tail',git='138039839477f6728547e13d484bcf92a1076281'))
    (folder/'tables').mkdir()
    def free(i):
        stat=read(head/'status.json')
        return 'done'in stat and stat['done']+3<=i and not (head/'exit_code').exists()
    written=[]
    for i in phase:
        if not free(i):break
        m,s,j=seq[i]
        dest=GL/'tables'/('.'.join((m,s,j,'csv')))
        if dest.exists():continue
        path=folder/(m+'.csv.gz')
        if not path.exists():path.write_bytes((GL/path.name).read_bytes())
        assert filehash(path)==read(GL/'frames.json')[m]['frame']
        state=memory()
        assert state['headroom_gib']>7 and state['disk_free_gib']>14
        print(now(),'additional RQ2 fitting',m,s,'position',i+1,flush=True)
        start=time.monotonic()
        pulse=start
        task=subprocess.Popen([str(R),'--vanilla',str(RS),str(folder),m,s,j],cwd=ROOT)
        paused=False
        try:
            while task.poll() is None:
                if time.monotonic()>=pulse:
                    stat=dict(time=now(),pid=task.pid,model=m,sample=s,analysis=j,done=len(written),
                              rank=i+1,elapsed=round(time.monotonic()-start,2),**memory())
                    save(folder/'status.json',stat)
                    pulse+=55
                # Limit only this low-priority R process, leaving CPU capacity to the GPU worker.
                try:task.wait(.8)
                except subprocess.TimeoutExpired:
                    if task.poll() is None:
                        task.send_signal(signal.SIGSTOP)
                        paused=True
                        time.sleep(.2)
                        task.send_signal(signal.SIGCONT)
                        paused=False
        finally:
            if paused:task.send_signal(signal.SIGCONT)
            if task.poll()is None:task.terminate();task.wait()
        candidate=folder/'tables'/dest.name
        assert task.returncode==0 and candidate.exists()
        rows=list(csvrows(candidate))
        assert len(rows)==6 and all(x['model']==m and x['sample']==s and x['analysis']==j for x in rows)
        if dest.is_file():
            assert filehash(candidate)==filehash(dest)
            break
        current=read(head/'status.json')
        assert i>current['done'] and not dest.exists()
        os.link(candidate,dest)
        written.append(dest.name)
        stat.update(time=now(),exit_code=0,elapsed=round(time.monotonic()-start,2),done=len(written),file_sha=filehash(dest))
        with (folder/'metrics.jsonl').open('a')as f:print(pack(stat),file=f)
        print(now(),'additional fit complete',dest.name,stat['elapsed'],flush=True)
    save(folder/'status.json',dict(time=now(),stage='complete',total=len(written),names=written))
if __name__=='__main__':fit_tail(*map(Path,sys.argv[1:]))

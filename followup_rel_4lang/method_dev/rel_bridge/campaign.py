"""Sequential controller with durable stage receipts and a fresh ID on every resume."""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from .models import BASE, ROOT, WORK, QW, IV, now, read, save, sha, log, memory, snapshot


def control(mode, run):
    if not __debug__ or mode not in ('all','pilot'):
        raise ValueError('Expected all or pilot, without -O')
    lock=(WORK/'.run.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    current=WORK/'latest.json'
    prior=read(current)['run_id'] if current.exists() else None
    def git(*args):
        return subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()
    info=dict(run_id=run.name,previous_run=prior,parent=os.getpid(),mode=mode,started=now(),seed=42,
              batch=4,dtype='bf16',device='cuda:0',commit=git('rev-parse','HEAD'),
              dirty=bool(git('status','--porcelain')),plan_hash=sha(WORK/'plan.json'),
              files={p.name:sha(p) for p in sorted(BASE.glob('*.py'))})
    save(run/'run.json',info)
    save(current,{'run_id':run.name})
    log('starting',info['run_id'],'previous',prior,'mode',mode)
    start=time.monotonic()
    state={'pid':os.getpid(),'started':now(),'state':'RUNNING','exit_code':None}
    def update(**extra):
        state.update(heartbeat=now(),elapsed_seconds=round(time.monotonic()-start),**memory(),**extra)
        if (run/'progress.json').exists():
            state['last_progress']=read(run/'progress.json')
        save(run/'status.json',state)
    def child(task,*args):
        update(task=task)
        cmd=[sys.executable,'-Bu','-m',__package__+'.'+args[0],*args[1:]]
        with subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.DEVNULL,pass_fds=(lock.fileno(),)) as proc:
            update(child=proc.pid)
            try:
                while proc.poll() is None:
                    try:
                        proc.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        update()
                        if time.monotonic()-start > 24*3600:
                            raise TimeoutError(task)
            except BaseException:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                raise
            update(child=None,child_exit_code=proc.returncode)
            if proc.returncode:
                raise RuntimeError(f'{task} failed with exit code {proc.returncode}')
    def stop(signum,frame):
        raise InterruptedError(str(signum))
    signal.signal(signal.SIGTERM,stop)
    try:
        for model in ([IV] if mode=='pilot' else [IV,QW]):
            stages=['pilot'] if mode=='pilot' else (['pilot','ground','factorial','scope'] if model==IV else ['factorial'])
            pending=[s for s in stages if not (WORK/model/s/'complete.json').exists()]
            if pending:
                if not (WORK/(model+'.files.json')).exists():
                    child('download '+model,'models',model)
                snapshot(model)
            child('inference '+model,'runner',model,str(run),mode)
        if mode=='all':
            child('analysis','analyze')
            assert (WORK/'summary.json').exists()
            assert read(WORK/'summary.json')['plan_sha256']==info['plan_hash']
        update(state='DONE',exit_code=0)
        log('DONE',run.name)
    except BaseException:
        update(state='FAILED',exit_code=1)
        raise


if __name__=='__main__':
    control(sys.argv[1],Path(sys.argv[2]).resolve())

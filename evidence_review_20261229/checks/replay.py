"""임시 사본만 이용하는 기준 커밋 검증. 원본에는 쓰지 않는다."""
import os, sys, subprocess as sp, tempfile, time, shutil
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
here=Path(__file__).resolve().parent
root=here.parents[1]
dev='0bc7e2de05b30befca035cda4c6b4b8b3b081bfe'
arc='e312f66fd906d40cb456f36c24887cb3caa161d9'
dist='5213236afdaf666a430a477587a420a81dac7b5e'
r='followup_rel_4lang/method_dev/reports/'
a='followup_rel_4lang/artifacts/'
paper=r+'paper/manuscript_tables.py'
cmds=[['python','-B',paper,'--check'],['git','cat-file','-e',arc+'^{commit}'],['python','-B',paper,'--check','--replay'],['python','reproduce.py']]
def say(*args): print(datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),*args,flush=True)
def git(*a):return sp.check_output(['git',*a],cwd=root,text=True).strip()
def export(dst,sha,paths):
    dst.mkdir()
    with sp.Popen(['git','archive',sha,*paths],cwd=root,stdout=sp.PIPE) as p:
        sp.run(['tar','-x','-C',dst],stdin=p.stdout,check=True)
        assert p.wait()==0
say('Python',sys.version,'numpy',np.__version__,'git',git('--version'),'Rscript',shutil.which('Rscript'))
for sha in [dev,arc,dist]:
    say('SHA',git('rev-parse',sha+'^{commit}'))
say('scope',root,'HEAD',git('rev-parse','HEAD'),'shallow',git('rev-parse','--is-shallow-repository'))
env=dict(os.environ,GIT_DIR=git('rev-parse','--absolute-git-dir'),GIT_OPTIONAL_LOCKS='0',PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1')
err=0
with tempfile.TemporaryDirectory(dir=root.parent,prefix='.mpr-isolated-') as tx:
    tmp=Path(tx)
    export(tmp/'dev',dev,['annotation/rel_text_dependency/outputs/rel_annotations_integrated_366.csv','01_code/results/analysis',*[r+k for k in ('paper','phase_b','review','ugif_results')],a+'mpr_gui_rel_margin010_20261201',a+'mpr_gui_6x6_margin010_20261201/by_dimension.csv',a+'mpr_gui_6x6_margin010_20261201/run/localized_b4.jsonl.gz',a+'qwen3_single4090_20261107/full_6x6.jsonl.gz'])
    export(tmp/'dist',dist,[])
    for i,c in enumerate(cmds):
        name='dist' if i==3 else 'dev'
        say(name,*c)
        t=time.monotonic()
        run=sp.run(c,cwd=tmp/name,env=env,capture_output=True,text=True)
        say('stdout',run.stdout.strip(),'stderr',run.stderr.strip(),'exit',run.returncode,'seconds',round(time.monotonic()-t,2))
        err+=run.returncode!=0
raise SystemExit(err)

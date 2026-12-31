"""Test the read-only release independently of ignored screenshots, personal caches and SQLite archives.
The temporary project is disposable and has no .git directory. No paid calls, GUI data or CUDA required.
"""
from pathlib import Path
import argparse,subprocess,tempfile,os,shutil,sys
from package_check import ROOT as N,files

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--partial',action='store_true')
    ap.add_argument('--portable-only',action='store_true')
    a=ap.parse_args()
    src=N.parent
    work=N/'work'
    work.mkdir(exist_ok=True)
    c=Path('/sys/fs/cgroup')
    assert shutil.disk_usage(work).free>5*2**30
    limit=(c/'memory.max').read_text().strip()
    if limit.isdigit():assert int(limit)-int((c/'memory.current').read_text())>4*2**30
    with tempfile.TemporaryDirectory(dir=work,prefix='replay.')as t:
        root=Path(t)/'dev'
        selected=list(files())
        if (N/'SHA256SUMS').is_file():selected.append(N/'SHA256SUMS')
        for f in subprocess.check_output(['git','-C',str(src),'ls-files','-z','01_code/src','01_code/configs',
                                           'followup_rel_4lang']).decode().split('\0'):
            if f and (f.endswith(('.py','.yaml')) or f.endswith('/reports/rel_bridge/summary.json')):
                candidate=src/f
                assert candidate.is_relative_to(src)and not candidate.is_symlink()
                selected.append(candidate)
        if a.partial:
            for sub in ['native']:
                selected.extend((work/'v24/partial'/sub).glob('*'))
        for f in selected:
            assert f.is_file()
            dest=root/f.relative_to(src)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
        pkg=root/N.name
        env=dict(os.environ,HOME=t,PYTHONPATH=os.pathsep.join(map(str,[root,root/'01_code/src',pkg])),
                TMPDIR=t,XDG_CACHE_HOME=t,HF_HOME=t,HF_HUB_CACHE=t,HF_HUB_OFFLINE='1',
                TRANSFORMERS_OFFLINE='1',CUDA_VISIBLE_DEVICES='',PYTHONNOUSERSITE='1')
        def run(prog,*args):
            print('checking',prog,*args,flush=True)
            result=subprocess.run([sys.executable,'-B',str(pkg/(prog+'.py')),*args],cwd=root,env=env,stdout=subprocess.PIPE)
            if result.returncode:
                print(result.stdout.decode()[-350:],file=sys.stderr)
                raise SystemExit(result.returncode)
        if not(a.partial or a.portable_only):
            run('package_check')
            run('replay_inputs')
            run('cases','rel::3/clock_6.jpg::en::ja')
            run('verify_results')
            run('within_choice')
            run('check_paper')
            run('probe_trace','--verify')
            run('recovery','--verify')
            run('numerical_bounds')
            run('compare_results','--verify')
        run('bridge_native',*(['--partial'] if a.partial else []))
        todo=['four25','supplement112']
        if not a.partial:todo+=['panel','extra_qwen3_vl_8b','extra_qwen3_vl_4b']
        for item in todo:run('portable',item)
        run('test_translation_resume')
        run('test_portable')
        print('Clean verification passed. No production work files used.',flush=True)
if __name__=='__main__':main()

"""Test the read-only release independently of ignored screenshots, personal caches and SQLite archives.
The temporary project is disposable and has no .git directory. No paid calls, GUI data or CUDA required.
"""
from pathlib import Path
import argparse,subprocess,tempfile,os,shutil,sys
from importlib.util import find_spec
from package_check import ROOT as N,files

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--partial',action='store_true')
    ap.add_argument('--portable-only',action='store_true')
    ap.add_argument('--checkpoint',action='store_true',help='validate all completed results while other models run')
    a=ap.parse_args()
    assert not(a.partial and a.checkpoint)
    if a.checkpoint and (N/'SHA256SUMS').is_file():
        print('Release manifest found. Verifying the full release instead of interim tables.',flush=True)
        a.checkpoint=False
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
            run('package_check',*(['--checkpoint'] if a.checkpoint else []))
            run('replay_inputs')
            run('cases','rel::3/clock_6.jpg::en::ja')
            run('verify_results',*(['--available'] if a.checkpoint else []))
            run('within_choice')
            run('check_paper')
            run('recovery','--verify')
            run('fit_replay',*(['--available'] if a.checkpoint else []))
            if not a.checkpoint or (pkg/'reviewed/tables/stem_optimizer.csv').exists():
                run('stem_optimizer')
            run('paper_diagnosis',*(['--available'] if a.checkpoint else []))
            run('paper_panel',*(['--available'] if a.checkpoint else []))
            if not a.checkpoint or (pkg/'reviewed/primary/SUPPLEMENT_KO.md').exists():
                run('paper_supplement',*(['--available'] if a.checkpoint else []))
            run('test_execution_review')
            run('execution_review',*(['--available'] if a.checkpoint else []))
            run('seed_scope',*(['--available'] if a.checkpoint else []))
            if not a.checkpoint:
                run('verify_groups')
                run('probe_trace','--verify')
                run('numerical_bounds')
                run('compare_results','--verify')
        run('bridge_native',*(['--partial'] if a.partial else []))
        todo=['four25','supplement112']
        if not a.partial:todo+=['panel','extra_qwen3_vl_8b','extra_qwen3_vl_4b']
        for item in todo:
            if a.checkpoint and not (pkg/'reviewed/resume'/item/'files.json').exists():
                assert item.startswith('extra_') and not (pkg/'reviewed/tables'/(item+'.csv.gz')).exists()
                continue
            run('portable',item)
        if not a.partial:
            run('portable','panel','--model','internvl25_8b','--edition','p03','--limit','1')
            if find_spec('torch') is not None:
                run('test_native_panel')
            else:
                print('Optional CPU adapter test skipped (PyTorch unavailable).', flush=True)
        run('test_translation_resume')
        run('test_portable')
        print('Clean verification passed. No production work files used.',flush=True)
if __name__=='__main__':main()

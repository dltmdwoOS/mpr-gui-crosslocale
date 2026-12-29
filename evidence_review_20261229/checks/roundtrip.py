"""모든 CSV를 임시 폴더에서 처음부터 재생한 후 byte 단위 대조."""
from lib import *
from tempfile import TemporaryDirectory
import shutil
assert (E/'EVIDENCE_INDEX.csv').is_file()
with TemporaryDirectory(dir=root,prefix='.mpr-check-')as tmp:
 dest=Path(tmp);c=dest/'checks';c.mkdir()
 for p in (E/'checks').glob('*.py'):shutil.copyfile(p,c/p.name)
 bad=False
 for step in 'replay controls orcf follow grids retrieval external extra provenance lineage screens flow index'.split():
  r=sp.run([sys.executable,'-Bu',str(c/(step+'.py'))],cwd=root,stdout=sp.PIPE,stderr=sp.STDOUT,text=True)
  log(step,r.returncode)
  if r.returncode:
   print(r.stdout[-800:]);raise SystemExit(r.returncode)
 paths1={p.name for p in dest.glob('*.csv')};paths2={p.name for p in E.glob('*.csv')}
 local_only={'B1_clock.csv','B4_Venus_invalid.csv'}
 assert paths1==paths2|local_only,paths1^paths2
 assert len(paths1)==39
 bad=[n for n in sorted(paths2)if sha(data(dest/n))!=sha(data(E/n))]
 log('tables',len(paths2),'byte differences',bad)
 assert not bad

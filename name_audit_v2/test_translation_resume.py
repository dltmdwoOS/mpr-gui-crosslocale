"""Small CPU-only restart tests using throwaway histories inside the ignored work tree."""
import tempfile, unittest
from translate24 import X, Path, save, objs, writejsonl, validate_prefixes

class Logs(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=X)
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.r = []
        for run, code, start in [('prefix',143,0),('suffix',0,2)]:
            d = self.root/run
            d.mkdir()
            (d/'exit_code').write_text(str(code))
            save(d/'run.json',dict(job_hash='A',resume=start))
            self.r.extend(dict(job=dict(version=v),translations=None if v=='after' else ['a'],
                               contract=dict(job_hash='A'),run=run)for v in ('before','after'))
            writejsonl(d/'metrics.jsonl',[dict(count=4,completed=start+1+i,
                        version=v,valid=i==0)for i,v in enumerate(('before','after'))])
    def check(self):
        return validate_prefixes(self.r,'suffix',self.root)
    def test_partial_metric_interrupt(self):
        f=self.root/'prefix/metrics.jsonl'
        f.write_text(f.read_text().splitlines()[0]+'\n{"time":')
        self.assertEqual(self.check()['prefix']['records'],2)
        self.assertEqual(self.check()['prefix']['metrics'],1)
    def test_refuse_reordered(self):
        self.r[1],self.r[2]=self.r[2],self.r[1]
        self.assertRaises(AssertionError,self.check)
    def test_refuse_edited_input(self):
        self.r[2]['contract']['job_hash']='B'
        self.assertRaises(AssertionError,self.check)
    def test_no_successful_successor(self):
        (self.root/'suffix/exit_code').write_text('1')
        self.assertRaises(AssertionError,self.check)
    def test_refuse_missing_completed_log(self):
        (self.root/'suffix/metrics.jsonl').write_text('')
        self.assertRaises(AssertionError,self.check)
    def test_offset_boundary(self):
        save(self.root/'suffix/run.json',dict(job_hash='A',resume=3))
        self.assertRaises(AssertionError,self.check)
    def test_legacy_intact(self):
        if not(X/'mlx_records.jsonl').exists():self.skipTest('no local historic MLX archive')
        results=list(objs(X/'mlx_records.jsonl'))
        self.assertEqual(sum(s['records']for s in validate_prefixes(results,results[-1]['run']).values()),270)

if __name__=='__main__':unittest.main()

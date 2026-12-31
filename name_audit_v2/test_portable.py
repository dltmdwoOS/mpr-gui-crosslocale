"""An interrupted resume and an intentional mismatch using small synthetic replies."""
import sqlite3,unittest,tempfile,io
from types import SimpleNamespace
from contextlib import redirect_stdout
import bridge_native as b
from base import N, X, ROOT, QW, Path, filehash, read

class Probe:
    def __init__(self):self.n=0
    def generate_batch(self,rs,*args,**kwargs):
        self.n+=1
        assert kwargs['score_labels'] and kwargs['system_prompt']==b.ENGLISH_FIXED_PROMPT
        assert set(r['gold_label']for r in rs)=={'A'}
        return [SimpleNamespace(raw_output='B' if i<2 else 'no',rendered_prompt='system '+r['question_raw'],
              prompt_token_count=11,output_token_count=1,label_summary=SimpleNamespace(scored_predicted_label='B'))
              for i,r in enumerate(rs)]

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=X)
        self.addCleanup(self.temp.cleanup)
        self.run_path=Path(self.temp.name)
        # No image decoder is used here. A text file only exercises the hash check.
        f=N/'source_index.json'
        h=filehash(f)
        rows=[dict(id='k%d'%j,image=str(f.relative_to(ROOT)),sha256=h,texts={'O':'question %d'%j})for j in range(5)]
        jobs=[[(j,'O')for j in range(4)],[(4,'O')]]
        digests=[[b.checksum([[rows[j]['id'],a,h,rows[j]['texts'][a]] for j,a in group]),group]for group in jobs]
        self.s=SimpleNamespace(rows=rows,jobs=jobs,inputs=digests,model=QW,frozen=dict(
                    model=dict(prompt_profile='short'),generation=dict(max_new_tokens=2)))
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        b.init(self.db);self.engine=Probe()
    def call(self,order):
        with redirect_stdout(io.StringIO()):
            b.infer(self.engine,self.s,self.run_path,self.db,'independent',order,lambda:{})
    def test_continue(self):
        self.call([0]);self.call([0,1]);self.call([0,1])
        self.assertEqual(2,self.engine.n)
        self.assertEqual(b.predictions(self.s,self.db)[0,3],(None,'B'))
    def test_no_reorder(self):
        self.call([0])
        self.assertRaises(AssertionError,self.call,[1,0])
        self.s.inputs[0][0]='changed'
        self.assertRaises(AssertionError,self.call,[0,1])
    def test_new_input(self):
        self.s.rows[4]['texts']['O']+='!'
        self.assertRaises(AssertionError,self.call,[0,1])
        self.assertEqual(1,self.engine.n)
    def test_broken_receipt(self):
        self.call([0])
        self.db.execute("update batches set answers='[]'")
        self.assertRaises(AssertionError,self.call,[0,1])
if __name__=='__main__':unittest.main()

"""Deliberately synthetic classifier responses, no model or retained score. Spot inconsistent masks."""
from tables24 import *
from panel_stats import analyze_model,read_matrix
import verify_results as v
from consolidate import validate
from tempfile import TemporaryDirectory
import unittest
import sys

class Tests(unittest.TestCase):
    def test_arm_alignment_and_bootstrap(self):
        folder=Y/'partial' if '--partial' in sys.argv else PROOF
        data={r['id']:r for r in objs(folder/'inclusion.jsonl.gz')}
        db=read_matrix(folder)
        n=sum(1 for _ in objs(folder/'inputs.jsonl.gz'))
        for r in data.values():
            if r.get('translation')=='pending':r['translation']='failed_first_generation'
        # Fake varying predictions, including invalid answers, are private and ephemeral.
        seq=[['ABCD'[j%4] if j%19 else None,'ABCD'[(3*j+1)%4]]for j in range(n)]
        ans=np.asarray(seq+[[None,None]],dtype=object)
        table,_=analyze_model('unit_test',data,db,ans,full=True)
        v.audit.update(data)
        v.parts.update({k:tuple(k.rsplit('::',2))for k in data})
        with TemporaryDirectory(dir=X)as tmp:
            v.P=v.D=Path(tmp)
            label='panel_unit_test'
            rowsz(v.P/'unit_test_panel.jsonl.gz',([i,x,z,x or '',[i],i,0]for i,(x,z)in enumerate(seq)))
            p=v.D/(label+'.csv.gz')
            gzrows(p,table,pa.COLS)
            validate(label,list(gzread(p)))
            if '--partial' in sys.argv:
                # Skip not-yet-present translations when validating physical union.
                # No affected arm may be scored on such a row before its answer is ready.
                self.assertTrue(any(t.get('translation')=='failed_first_generation' for t in data.values()))
            v.panel('unit_test',folder)
            self.assertGreater(v.fixed[label],400)
            small=next(iter(v.tables[label].values()))
            cell=next(iter(small.values()))
            corrupt=dict(cell,lo='10000')
            self.assertRaises(AssertionError,validate,label,[corrupt])
            self.assertRaises(AssertionError,validate,label,[cell,cell])
if __name__=='__main__':
    unittest.main(argv=sys.argv[:1])

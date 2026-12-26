import unittest
from followup_rel_4lang.method_dev.heldout_followup import poly_solver as s


class TestChart(unittest.TestCase):
    def test_number(self):
        self.assertTrue(s.grades(" １５ %","15","ja")["exact"])
        self.assertTrue(s.grades("19,27","19.27","fr")["exact"])
        self.assertTrue(s.grades("1,400","1400","en")["exact"])
        self.assertFalse(s.grades("20 or 21","20","en")["parsed"])
        self.assertFalse(s.grades("","20","en")["relaxed"])
        self.assertFalse(s.grades("0.15","15%","en")["relaxed"])
        self.assertTrue(s.grades("95","100","zh")["relaxed"])
        self.assertFalse(s.grades("94.99","100","zh")["relaxed"])
        self.assertFalse(s.grades("2005","2000","en")["exact"])

    def test_reuse(self):
        row=dict(id="a",sha="sha",image="a.png",src="en",dst="ja",stems=dict(O="A",M="B",Rot="B"))
        self.assertEqual(len(s.requests([row])[0]),2)
        self.assertEqual(len(s.requests([row,dict(row,dst="zh",sha="other")])[0]),4)

    def test_counts(self):
        r=dict(item="a",grades={k:s.grades("19" if k=="M" else "","20","en") for k in s.ARMS})
        stats=s.summarize([r,r])
        self.assertEqual(stats["M-O"]["gain"],2)
        self.assertEqual(stats["M"]["exact"],0)
        self.assertEqual(stats["Rot-M"]["loss"],2)

    def test_resume(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import io

        def mock_batch(prompts,cap):
            items=[s.json.loads(t.split("\n\n",1)[1])["strings"] for t in prompts]
            return [s.json.dumps(dict(translations=["X"+x for x in names])) for names in items]

        rows=[dict(id=str(i),item=str(i),src="en",dst="fr",job="key",level="Retrieval",
                   names=["A"],stems=dict(O="A",M="B",Rot="C"),gold="20",sha="sha",image="img") for i in range(2)]
        jobs={"key":dict(family="t_stem_auto",n=1,prompt='translation\n\n{"strings":["A"]}')}
        with tempfile.TemporaryDirectory(dir=s.a.ROOT) as folder, patch.object(s,"OUT",Path(folder)), \
             patch.object(s,"guard"),patch.object(s,"snapshot"),patch.object(s.p,"text_generator",return_value=mock_batch) as gen, \
             patch.object(s,"predictor",return_value=lambda batch:["20"]*len(batch)) as pred,redirect_stdout(io.StringIO()):
            import copy
            with patch.object(s,"inputs",side_effect=lambda:(copy.deepcopy(rows),jobs)):
                for _ in range(2):
                    s.translate()
                    s.solve()
                    s.score()
                self.assertEqual(s.q.read_json(s.OUT/"results.json")["unique"],4)
                gen.assert_called_once()
                pred.assert_called_once()
